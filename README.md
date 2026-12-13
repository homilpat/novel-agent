<div align="center">

# Novel Agent

**An AI co-writer for long web serials that never forgets what happened in episode 1.**

[**▶ Watch the demo video (2 min)**](https://youtu.be/PJ6yW5nVBAI)

![Python 3.12](https://img.shields.io/badge/python-3.12-3b6e5b) ![MCP server](https://img.shields.io/badge/MCP-server-3b6e5b) ![Claude Opus 5.5](https://img.shields.io/badge/Claude-Opus%205.5-b0755a) ![Neo4j](https://img.shields.io/badge/Neo4j-knowledge%20graph-3b6e5b) ![License MIT](https://img.shields.io/badge/license-MIT-8b938e)

<sub>Agent Stack 48 · Specialized AI Agents · Tool for AI Agents · Human+Tech</sub>

[![Novel Agent: an AI co-writer that never forgets episode 1. Click to watch the demo video](docs/images/cover.png)](https://youtu.be/PJ6yW5nVBAI)

</div>

Novel Agent plans, writes, checks and records each episode with the author. It keeps the whole story as a knowledge graph that grows with every episode. The graph lives behind its own MCP server, so Claude Code or any other MCP host can use the same memory.

## Contents
1. [Background](#1-background)
2. [Why we built it](#2-why-we-built-it)
3. [Problems and solutions](#3-problems-and-solutions)
4. [Architecture, following the author](#4-architecture-following-the-author)
5. [Expected impact](#5-expected-impact)
6. [Limits and next steps](#6-limits-and-next-steps)
7. [Quick start](#quick-start)

## 1. Background
Web serials are written one episode at a time, for hundreds of episodes. A popular serial keeps going for months or years, and every new episode has to agree with everything before it. Authors write on a deadline, often an episode a day, with no time to reread 300,000 words first.

AI can draft fast, but somewhere around episode 30 it starts to drift (and often the author does too):

- a character who died in episode 12 walks back into a scene,
- two rivals are suddenly friends again with no reason,
- one item is in two pockets at once,
- a sharp, distinct voice fades into the same bland tone as everyone else,
- the ending of each episode stops making readers want the next one.

Long context windows don't fix this. The facts are scattered across the whole text, and nothing tells the model which version of a relationship is the current one.

## 2. Why we built it
**Give the story a memory, and keep the author in charge.**

| Principle | What it means |
|---|---|
| **The author is the author** | The AI proposes directions and the author picks. Anything the AI invents, such as a new character or a rewritten portrait, waits for the author's approval. |
| **Memory is infrastructure** | Facts live in a knowledge graph with a timeline, not in an ever-longer prompt. Each episode gets exactly the state of the story it needs. |
| **Reusable by any agent** | The memory is an MCP server. Our agent uses it, and so can Claude Code or any other MCP host. |

## 3. Problems and solutions

| What goes wrong in long serials | What Novel Agent does |
|---|---|
| A dead character walks back in | Status is a timeline edge (active, left the story, dead). Naming a departed character in a scene raises an alert. |
| Relationships quietly reset | Each relationship edge is valid from episode N; the writing context always carries the current one. |
| One item in two pockets | Ownership edges. A handover from someone who doesn't hold the item is refused. |
| Voices fade into the same tone | Three-layer personality (core, portrait, traits since), with voice and "never does" in every writing context, plus a per-character review checklist. |
| Context overflows after 100 episodes | Context is built for one point in the story. Anything cut is named, with a way to look it up, instead of being silently dropped. |
| Prose reads as AI, endings fall flat | Code checks plus a Claude editor pass. A hard issue triggers exactly one automatic revision. |

**Every fact has a timeline.** Each fact is an edge that is valid *from episode N until episode M*. Nothing is overwritten, so the graph can answer questions about any point in the story:

<p align="center"><img src="docs/images/graph-timeline.gif" width="430" alt="The relationship graph replayed from episode 1 to episode 7: new characters join, relationships change, a dead character fades"><br><sub>The on-screen relationship graph, replayed over seven episodes the agent wrote</sub></p>

| Question | Answer from the graph |
|---|---|
| Who held the old radio in episode 3? | Jian, by the ownership edge valid from episode 3 |
| How did Jian see Doyun in episode 1, and later? | "wary" from episode 1, "trust" from episode 3 |
| Is a character alive at episode 40? | The status edge valid at episode 40 |
| What role did a character have at episode 4? | The role edge valid at episode 4 (lead, supporting or minor) |

<sub>The first two rows are real output from `scripts/smoke.py`.</sub>

**Characters grow without drifting.** Personality has three layers: the author's core description (never changed by the AI), the current portrait (rewritten by the AI when enough has changed, approved by the author), and every trait revealed or changed since that portrait, each tied to the event that caused it. Roles change too: minor characters who keep returning get promoted, leads can step back, characters die or leave, and each change is recorded at the episode it happened.

**The record can't fall behind.** The next episode's writing context is refused until the previous episode is recorded.

## 4. Architecture, following the author
What the author does, and what runs underneath at each step:

```mermaid
flowchart TD
    P["1 · Pitch in plain English"] --> S["Story and cast set up<br/>(author approves AI-added characters)"]
    S --> O["2 · 3-5 directions for the next episode"]
    O -->|author picks| W["3 · Episode written<br/>(streamed live)"]
    W --> C["4 · Draft check<br/>code + Claude editor"]
    C -->|hard issue| R["One automatic revision"]
    R --> X
    C -->|ok| X["5 · Extract what happened"]
    X --> G[("Knowledge graph<br/>via MCP")]
    G -->|context as of the last episode| O
```

| Author's step | Agent and Claude | MCP tool | Graph |
|---|---|---|---|
| 1. Pitch, approve the cast | Structured setup: story, cast, suggested characters | `work`, `character` | Characters and roles |
| 2. Pick a direction | Plans distinct options: payoff, rising tension, relationship, foreshadowing payoff, twist, or the author's own | `context_for` | State as of the last episode |
| 3. Watch it written | Writes 2,000-2,500 words, streamed to the screen | `context_for` | Cast, voices, never-does |
| 4. Draft check | Code measures length, phone-friendly sentences and paragraphs, repetition; a Claude editor judges AI clichés, emotions named instead of shown, an ending with no hook | `check_draft` | Who is dead or gone |
| 5. Record | Extracts the facts as structured output | `commit_episode` | New edges valid from this episode |
| Explore | Read-only views and the relationship slider | `state` | Any episode, replayed |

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

- **The agent is an MCP client of its own server.** Every read and write goes through the same tools an outside host would use.
- **Code owns the order of steps; Claude owns the creative and judgment work**, with structured outputs for plans, extraction and the editor verdict.
- **People never see internals.** Tools return a plain-English `summary` for people and structured `data` for the next call. Internal IDs, codes and field names never reach the author, and tests enforce it.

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

### The screen

| Pitch and cast approval | Directions for the next episode |
|---|---|
| ![Story setup from a pitch, with AI-suggested characters waiting for approval](docs/images/setup.png) | ![Distinct directions for the next episode](docs/images/directions.png) |

<table>
<tr>
<td width="55%"><img src="docs/images/studio.png" alt="The writing studio: episode list, the episode, and the relationship graph as of that episode"></td>
<td><img src="docs/images/mobile.png" alt="The same app on a phone: the start screen and the relationship graph tab"></td>
</tr>
<tr>
<td><sub>The writing studio on a desktop</sub></td>
<td><sub>On a phone, the three panels become tabs</sub></td>
</tr>
</table>

## 5. Expected impact
Measured on real runs with Claude Opus 5.5, one English episode:

| Step | Time | Cost (estimate) |
|---|---|---|
| Story setup from a pitch | ~8 s | ~$0.03 |
| Directions for the next episode | ~9 s | ~$0.03 |
| Writing (2,300 words, streamed) | ~75 s, first words after 6-19 s | ~$0.07-0.13 |
| Draft check (code + Claude editor) | ~3 s | ~$0.02 |
| Extraction and recording | ~10 s | ~$0.05-0.07 |

- **About $0.20-0.30 per episode**, so a 100-episode serial costs roughly $20-30 in API usage. Costs are estimates from token counts and exclude thinking tokens.
- **13 of the 21 drift problems** we catalogued are addressed in this build (one partly); the rest are mapped in [docs/coverage.md](docs/coverage.md).
- **For authors:** fewer continuity errors to catch by hand, and every AI suggestion stays under their control.
- **For agent builders:** a drop-in MCP memory for long-form generation: serial fiction today; game quests, tabletop campaigns and scripts next.

## 6. Limits and next steps

| Where it stands | What comes next |
|---|---|
| Single author per story; no sign-in yet | Accounts and a list of your stories |
| Check thresholds and the editor pass are tuned by judgment, tested on real episodes | Foreshadowing tracker that reminds the author to pay it off |
| English only for now | Per-character knowledge, so no one knows what they shouldn't |
| Who-knows-what, foreshadowing and game-style stat windows aren't tracked yet | Stat windows for game-system serials, checked against the record; more languages |

## Quick start
Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22 with pnpm, and Neo4j 5.

```bash
git clone https://github.com/homilpat/novel-agent.git && cd novel-agent
docker run -d -p 7687:7687 -e NEO4J_AUTH=neo4j/your-password neo4j:5   # or any Neo4j 5
cp .env.example .env        # fill in ANTHROPIC_API_KEY and NEO4J_PASSWORD
uv sync
cd design && pnpm install && pnpm build && cd ..
uv run --env-file .env novel-agent    # open http://127.0.0.1:8787
```

### Use the MCP server from Claude Code
```bash
claude mcp add novel -e NEO4J_PASSWORD=your-password -- uv run --directory /path/to/novel-agent novel-mcp
```
Then ask Claude Code to start a story. It gets the writing context, writes, checks the draft and records the episode with the tools above.

### Tests
```bash
uv run --env-file .env pytest      # 39 tests; database tests skip without Neo4j
uv run --env-file .env python scripts/smoke.py   # a three-episode story through the MCP tools
```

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
api/            Vercel entry point
docs/           architecture, data design, coverage of the 21 drift problems
tests/          engine, presenter, draft, web flow, and a no-absolute-paths check
```

## License
MIT. See `LICENSE`.
