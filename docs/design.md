# Novel MCP Detailed Design (hackathon edition)

The overall structure and scope are in `docs/architecture.md`; values chosen arbitrarily are in `docs/development/open-decisions.md`.
This document fixes the inputs, outputs, and processing rules that must be settled before writing code.

---

## 1. Common rules

### 1.1 Referring by name
- The host LLM refers to characters and items by **name or alias**. The server converts them to ids.
- Conversion order: exact `Character.name` match -> exact `Alias.name` match -> this commit's `new_entities` -> otherwise reject that entry
- The server creates ids: characters `c1, c2, ...`, items `i1, i2, ...`, events `e{episode}_{sequence}`. The LLM must not invent ids.

### 1.2 Tool return format
```
Success: {"summary": "<sentence to show the author>", "data": {<structured values for the LLM>}}
Failure: {"summary": "<sentence saying what failed and why>", "data": {"rejected": [...]}}
```
- `summary` contains no ids, English code values, field names, or brackets (`{}[]`). Only the presenter creates it.
- Even when an exception occurs, return a sentence such as "A problem came up while recording, so this episode was not saved" instead of a stack trace.

### 1.3 Work scope
Every tool takes `work_id`. Every node has `work_id`, and every query always filters by `work_id`.

---

## 2. Tool inputs and outputs

### 2.1 `work`
| action | Input | data |
|---|---|---|
| create | title, genre, target_eps, logline (optional) | work_id |
| get | work_id | title, genre, target episodes, last recorded episode, character list (name, tier) |

`work_id` is `w` + 6 random characters.

### 2.2 `character`
| action | Input | data |
|---|---|---|
| upsert | work_id, name, aliases[], tier(main/support/extra), personality{core, inner, situational[{when, behavior}], speech, charm_points[]}, arc{lie, truth, direction}, backstory[{when, event, shaped}], origin(author/ai) | id |
| get | work_id, name | the full character + aliases |

- upsert looks up by name: it edits if found and creates if not. Only the fields passed in are changed.
- personality, arc, and backstory are not forced into a structure; they are stored as JSON strings in node properties (Neo4j cannot hold nested objects as properties).

### 2.3 `context_for`
| Input | Output |
|---|---|
| work_id, ep (episode to write), characters[] (names of characters expected to appear, optional) | `text`: one block of writing context (order below) |

1. Progress: "This is episode 12, target 100 episodes"
2. Summaries of the previous 3 episodes
3. Per character: tier, core, inner, situational, speech, arc direction, 3 most recent facets (only those before ep)
4. Relationships among those characters (as of ep)
5. Their belongings (as of ep)

If `characters` is not given, the characters from the previous episode are used. Above 16,000 characters, shrink item 2 to 2 episodes, then drop minor characters.
Only the LLM reads this tool's output, so the summary is a single line: "Writing context for episode 12 is ready."

### 2.4 `commit_episode`
| Input | Description |
|---|---|
| work_id | |
| ep | episode number |
| text | the full text (used to compute omission warnings) |
| extraction | the format in section 3 below |

data: new characters, promotions, relationship changes, item moves, facets, omission warnings, rejected entries (with ids)

### 2.5 `state`
| kind | Input | data |
|---|---|---|
| character | work_id, name, ep | personality, arc, facets up to that episode in time order (episode, type, content, summary of the triggering event) |
| relations | work_id, ep | relationships as of that episode (who, toward whom, state, since when) |
| items | work_id, ep | owner of each item as of that episode |

### 2.6 `report` (if time allows)
| kind | data |
|---|---|
| ai_usage | author of each episode's text (human/ai/mixed), tally of character-setting sources (author/AI) |

---

## 3. Extraction JSON (commit input)

```json
{
  "summary": "Jian posts the timer photo in the group chat",
  "author": "ai",
  "characters_present": ["Doyun", "Jian", "Captain Park"],
  "new_entities": [
    {"type": "Character", "name": "Captain Park", "note": "old man at the pier"},
    {"type": "Item", "name": "waterproof chip", "owner": "Doyun"}
  ],
  "events": [
    {"key": "a", "summary": "Jian makes the photo public", "participants": ["Jian"], "causes": []},
    {"key": "b", "summary": "Doyun hands the chip to Gangmo", "participants": ["Doyun", "Gangmo"], "causes": ["a"]}
  ],
  "changes": [
    {"kind": "relation", "subject": "Doyun", "object": "Jian", "value": "colleague", "trigger": "a"},
    {"kind": "item_move", "item": "waterproof chip", "from": "Doyun", "to": "Gangmo", "trigger": "b"}
  ],
  "facets": [
    {"char": "Haesuk", "text": "gets kinder when anxious", "type": "reveal"},
    {"char": "Doyun", "text": "starts putting people before causes", "type": "change", "trigger": "b"}
  ]
}
```

| Field | Required | Rule |
|---|---|---|
| summary | yes | One or two sentences |
| author | yes | ai, human, mixed |
| characters_present | yes | Name or alias |
| new_entities | no | Character (name, note), Item (name, optional owner) |
| events[].key | yes | A short name used only within this commit. The server converts it to `e{episode}_{sequence}` |
| events[].causes | no | A key from the same commit, or an event id from an earlier episode |
| changes.relation | | subject, object, value (relationship state in a word or two). Directional |
| changes.item_move | | item and to are required. from is for checking the current owner (no check if omitted) |
| changes[].trigger | no | An event key from this commit |
| facets[].type | yes | reveal or change. **change requires trigger** |

---

## 4. commit processing rules

Processed in order inside one transaction. Rejecting an individual entry does not block saving the rest.

| Step | Rule | Result |
|---|---|---|
| 0. Episode number | If the episode is already recorded, change nothing and return "already recorded" (guards against resends). If it is greater than last episode + 1, reject everything | |
| 1. Format | pydantic validation failure -> reject everything, with a sentence saying which entry is wrong and why | |
| 2. New entries | If a new_entities name equals an existing name or alias, **do not create a new one; treat it as the existing one** and warn | A new character gets tier extra |
| 3. Name conversion | Order in 1.1. Reject only the events, changes, and facets containing a name that was not found | |
| 4. Item move check | If from is given and differs from the current owner, reject | |
| 5. Write | Episode, APPEARS_IN, Event, Change, state edges, Facet | |
| 6. Promotion | An extra who appears in this episode is promoted to support if they appeared in 2 or more episodes or have an open relationship with a main character | |
| 7. Omission warning | A name or alias (2 or more characters) of any character in the work appears in the text but not in characters_present | Warning only |

### 4.1 Writing state edges (Cypher outline)

```cypher
// Relationship change: close the existing open edge and open a new one
MATCH (a:Character {work_id:$w, id:$s}), (b:Character {work_id:$w, id:$o})
OPTIONAL MATCH (a)-[old:RELATES]->(b) WHERE old.to_ep IS NULL
SET old.to_ep = $ep
CREATE (a)-[:RELATES {state:$value, from_ep:$ep, to_ep:null, via_change:$cid}]->(b)

// Item move: close the open OWNS edge, keyed on the item
MATCH (i:Item {work_id:$w, id:$item}), (to:Character {work_id:$w, id:$to})
OPTIONAL MATCH (:Character)-[old:OWNS]->(i) WHERE old.to_ep IS NULL
SET old.to_ep = $ep
CREATE (to)-[:OWNS {from_ep:$ep, to_ep:null, via_change:$cid}]->(i)
```

### 4.2 Point-in-time lookup condition
`r.from_ep <= $ep AND (r.to_ep IS NULL OR r.to_ep > $ep)`

### 4.3 Change node
`{work_id, id, kind, value, ep, idempotency_key: "<work_id>:<ep>:<sequence>"}`, created with `MERGE`.
Connected with SUBJECT, OBJECT, FROM, TO, IN_EPISODE, and TRIGGERS.

---

## 5. Summary shown to the author (presenter)

```
Episode 12 recorded.
- New character: Captain Park (minor)
- Promoted to supporting: Captain Park (second appearance)
- Relationship change: Doyun -> Jian "colleague"
- Item moved: waterproof chip (Doyun -> Gangmo)
- Trait revealed: Haesuk "gets kinder when anxious"
- Trait changed: Doyun "starts putting people before causes"
Please check: "Gangmo" appears in the text but is not in this episode's cast.
Not saved: I could not find a character named "Chilseong", so I left out the 1 relationship change that involves that character.
```

- Empty items are dropped, line and all. Tiers are written as lead, supporting, minor.
- Example error sentences
  - Skipped episode number: "Episode 11 has not been recorded yet, so I can't record episode 12."
  - Format error: "Event 2 has no summary, so this episode was not saved."
  - DB connection failure: "I couldn't connect to the record store. Please try again in a moment."

---

## 6. Module boundaries

| Module | Does | Does not do |
|---|---|---|
| `server.py` | Registers tools, validates input with schema, calls graph, calls presenter | Cypher, building sentences |
| `schema.py` | pydantic models (Work, CharacterIn, Extraction, etc.) | DB access |
| `graph.py` | All Cypher. In commit, one function is one transaction | Building sentences |
| `presenter.py` | graph result (dict) -> English sentences | DB access |

graph functions return results as dicts. Example: `commit_episode(...) -> {"new_characters": [...], "promoted": [...], "relations": [...], "item_moves": [...], "facets": [...], "missing": [...], "rejected": [...]}`

---

## 6-1. State is built by reapplying the records

Every state edge is the result of applying a Change. commit applies new Changes one by one; revise deletes all state edges and then reapplies the applied Changes in episode and sequence order. Both use the same `apply_change` function.

| Change kind | State edge | Direction | Scope closed before opening a new one | Phase |
|---|---|---|---|---|
| relation | RELATES {state} | character -> character | Between the same two characters | 1 |
| item_move | OWNS | new owner -> item | All ownership of that item | 1 |
| move | LOCATED | character -> location | All locations of that character | 1 |
| status | STATUS {state: active, exited, dead} | character -> that episode | All statuses of that character | 1 |
| role | ROLE {state: main, support, extra} | character -> itself | All roles of that character | 1 (registration, automatic promotion, AI extraction, and author edits all leave one) |
| speech | SPEAKS_TO {level, title} | character -> character | Between the same two characters | 2 |
| knowledge | KNOWS {mode: knows, hides, believes} | character -> fact | Between the same character and fact | 3 |
| item_value | (no edge; updates the item value) | | | 3 |

A Change also holds the target ids as properties (`subject_id`, `object_id`, `from_id`). Reapplication reads only the properties. The SUBJECT and OBJECT edges exist to show the graph.

## 6-2. What phase 1 adds to the extraction JSON

```json
{
  "picked_by": "author",
  "new_entities": [{"type": "Location", "name": "pier"}],
  "changes": [
    {"kind": "move", "subject": "Doyun", "to": "pier", "trigger": "a"},
    {"kind": "status", "subject": "Captain Park", "value": "dead", "trigger": "b"}
  ]
}
```

- `picked_by`: who chose this episode's direction (author, ai). Used in place of a choice-recording tool
- A new item's `owner` is recorded internally as an item_move Change (with no previous owner), so that reapplication can rebuild it
- status values: active (including return), exited, dead

## 6-2-1. Personality: core + current portrait + traits that arose afterward

Personality traits are not split into "valid/invalid". Change is gradual and sometimes reverses, and contradictory traits coexisting is what gives depth.

| Layer | Storage | What goes into the context |
|---|---|---|
| Core | Character.personality.core (author; can be locked) | Always |
| Current portrait | Portrait node {ep, text}. Added through `portraits` in an episode record. Old ones are not deleted | The most recent one as of that episode |
| Traits that arose afterward | Facet nodes | All traits after the current portrait |

When 5 or more traits pile up after the portrait, the commit result includes "Please rewrite the portrait." The server does not judge which traits are still valid.

## 6-3. Enforcing records
If ep is not 1 and episode ep-1 has not been recorded, `context_for` (and `plan_next` from phase 3) returns "Episode N has not been recorded yet. Please record it first." instead of the context.

## 6-4. Tool call log
Every tool call leaves a `ToolCall {work_id, ts, tool, summary}`. The summary is the first line of the sentence the presenter produced.

## 7. Test list

| File | Cases |
|---|---|
| `test_commit.py` | A new minor character is registered automatically / Promotion to supporting on a second-episode appearance / When a relationship changes the previous edge is closed, and a lookup at episode 1 returns the old relationship / An item move from a non-owner is rejected / Resending the same episode creates no duplicates / A skipped episode number is rejected / A name that was not found rejects only that entry / A change facet without trigger is a format error / A name that is in the text but not in the cast triggers a warning |
| `test_presenter.py` | No summary sentence contains the patterns `c\d+`, `i\d+`, `e\d+_\d+`, `w[a-z0-9]{6}`, uppercase codes, or `{}[]` |
| `test_no_abs_paths.py` | No repository file contains drive-letter paths, home-folder paths, or user names |

`test_commit.py` uses a test-only `work_id` and deletes it when finished. If it cannot connect to Neo4j, it is skipped.
