# Novel Agent

**An AI co-writer for long web serials that never forgets what happened in episode 1.**

Novel Agent plans, writes, checks and records each episode with the author, and keeps the whole story as a knowledge graph that grows with every episode. The graph lives behind its own MCP server, so Claude Code or any other MCP host can use the same memory.

![The writing studio: episode list, the next episode, and the relationship graph as of the current episode](docs/images/studio.png)

## The problem
A web serial runs for hundreds of episodes. Somewhere around episode 30, the AI (and often the author) starts to drift:

- a character who died in episode 12 walks back into a scene,
- two rivals are suddenly friends again with no reason,
- one item is in two pockets at once,
- a sharp, distinct voice fades into the same bland tone as everyone else,
- the ending of each episode stops making readers want the next one.

Long context windows don't fix this. The facts are scattered across 300,000 words, and nothing tells the model which version of a relationship is the current one.

## What Novel Agent does

```mermaid
flowchart LR
    P["Pitch in plain English"] --> S["Story and cast set up<br/>(author approves AI-added characters)"]
    S --> O["3-5 directions for the next episode"]
    O -->|author picks| W["Claude writes the episode<br/>(streamed live)"]
    W --> C["Draft check<br/>code + Claude editor"]
    C -->|hard issue| R["One automatic revision"]
    R --> X
    C -->|ok| X["Extract what happened"]
    X --> G[("Knowledge graph<br/>via MCP")]
    G -->|context as of the last episode| O
```

1. **Pitch in plain English.** "A royal scribe who came back from her own execution..." The agent sets up the story and cast, and suggests characters the story will need. The author approves or rejects each one.
2. **Pick a direction.** For each episode the agent offers distinct directions: Payoff, Rising tension, Relationship, Foreshadowing payoff, Twist. The author picks one or writes their own.
3. **Watch it being written.** Claude writes 2,000-2,500 words, streamed to the screen as it goes.
4. **Draft check.** Code measures what code measures well (length, phone-friendly sentences and paragraphs, repetition). A quick Claude editor pass judges what needs judgment (AI-sounding clichés, emotions named instead of shown, an ending with no hook). A hard issue triggers exactly one automatic revision.
5. **Record.** The agent extracts the facts and records them through the MCP server. Anything the AI invented, such as a new character or a rewritten portrait, waits for the author's approval.

## Why a knowledge graph
Every fact is an edge that is valid **from episode N until episode M**. Nothing is overwritten, so the graph can answer questions about any point in the story:

| Question | Answer from the graph |
|---|---|
| Who held the old radio in episode 3? | Jian, by the ownership edge valid from episode 3 |
| How did Jian see Doyun in episode 1, and later? | "wary" from episode 1, "trust" from episode 3 |
| Is a character alive at episode 40? | The status edge valid at episode 40 (active, left the story, or dead) |
| What role did a character have at episode 4? | The role edge valid at episode 4 (lead, supporting or minor) |

(The first two rows are real output from `scripts/smoke.py`.)

The relationship graph on screen has a slider that replays these edges episode by episode.

**Personality has three layers**, so characters grow without losing who they are: the author's core description, the current portrait (rewritten by the AI and approved by the author), and every trait revealed or changed since that portrait, each tied to the event that caused it.

**Roles change over time.** Minor characters who keep returning get promoted, leads can step back, characters die or leave. Each change is recorded at the episode it happened.

**The record can't fall behind.** The next episode's context is refused until the previous episode is recorded. When the context would overflow, it says what was left out ("Look them up with the state tool if needed") instead of silently dropping it.

## Architecture

```mermaid
flowchart TB
    UI["Web screen<br/>React + Vite, designed in Figma Make"] -->|HTTP + server-sent events| API["novel-agent<br/>Starlette API + agent workflow"]
    API -->|Claude API: plan, write, judge, revise, extract| CL["Claude Opus 5.5"]
    API -->|MCP over stdio| MCP["novel-mcp<br/>MCP server"]
    HOST["Claude Code or any MCP host"] -->|MCP| MCP
    MCP --> P["presenter<br/>plain-English sentences"]
    MCP --> D["draft checks"]
    MCP --> GE["graph engine"]
    GE --> N[("Neo4j")]
```

- The agent is itself an MCP client: every read and write goes through the same tools an outside host would use.
- Code owns the order of steps; Claude owns the creative and judgment work (structured outputs for plans, extraction and the editor verdict).
- Tools return a plain-English `summary` for people and structured `data` for the next call. Internal IDs, codes and field names never reach the author, and tests enforce it.

### MCP tools

| Tool | What it does |
|---|---|
| `work` | Create a story, or read its state |
| `character` | Add or update a character (core, voice, never-does, aliases, role) |
| `context_for` | Writing context for episode N, as the story stood after episode N-1 |
| `check_draft` | Measure a draft: length, phone-friendly style, repetition, departed characters named |
| `commit_episode` | Record an episode: cast, events, relationship, item, location, status and role changes, traits, portraits |
| `state` | Look up a character, the relationships or the items at any episode |
| `review` (prompt) | Per-character self-review checklist for a draft |

## Quick start
Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22 with pnpm, and Neo4j 5.

```bash
docker run -d -p 7687:7687 -e NEO4J_AUTH=neo4j/your-password neo4j:5   # or any Neo4j 5
cp .env.example .env        # fill in ANTHROPIC_API_KEY and NEO4J_PASSWORD
uv sync
cd design && pnpm install && pnpm build && cd ..
uv run --env-file .env novel-agent    # open http://127.0.0.1:8787
```

### Use the MCP server from Claude Code
```bash
claude mcp add novel -e NEO4J_PASSWORD=your-password -- uv run --directory /path/to/novel-mcp novel-mcp
```
Then ask Claude Code to start a story. It gets the writing context, writes, checks the draft and records the episode with the tools above.

### Tests
```bash
uv run --env-file .env pytest      # 36 tests; database tests skip without Neo4j
uv run --env-file .env python scripts/smoke.py   # a three-episode story through the MCP tools
```

## Measured on real runs
Claude Opus 5.5, one English episode:

| Step | Time | Cost (estimate) |
|---|---|---|
| Story setup from a pitch | ~8 s | ~$0.03 |
| Directions for the next episode | ~9 s | ~$0.03 |
| Writing (2,300 words, streamed) | ~75 s, first words after 6-19 s | ~$0.07-0.13 |
| Draft check (code + Claude editor) | ~3 s | ~$0.02 |
| Extraction and recording | ~10 s | ~$0.05-0.07 |

About $0.20-0.30 per episode, so a 100-episode serial costs roughly $20-30 in API usage. Costs are estimates from token counts and exclude thinking tokens.

## Project layout
```
novel_mcp/
  server.py     MCP server and tool definitions
  graph.py      Neo4j reads and writes (all Cypher lives here)
  draft.py      draft checks
  presenter.py  every sentence a person sees
  agent.py      co-writer workflow and Claude calls
  web.py        web API with streaming
design/         web screen (React + Vite + Tailwind)
docs/           architecture, data design, coverage of the 21 drift problems, open decisions
tests/          engine, presenter, draft, web flow, and a no-absolute-paths check
```

## License
MIT. See `LICENSE`.
