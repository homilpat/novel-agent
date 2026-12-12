# Novel MCP: a knowledge-graph record keeper for long web-novel serialization

Writing a 100+ episode web novel with AI breaks down over time: characters forget who they trust, a dead side character walks back in, an item is in two pockets at once, and a personality drifts. This project keeps the whole story as a knowledge graph that grows with every episode, and gives the writing AI exactly what it needs to stay consistent.

It ships as two things built on one graph engine:

- **MCP server** (`novel-mcp`): tools any MCP host (Claude Code, Claude Desktop, ...) can use. The AI asks for writing context, writes the episode, then records what happened. The next episode is refused until the previous one is recorded, so the graph can never fall behind the story.
- **Co-writer agent** (`novel-agent`): a web API on top of the same tools. Claude proposes directions, the author picks one, Claude writes and extracts the facts, and the server records them. Anything the AI invented (new characters, rewritten character portraits) waits for the author's approval.

## What the graph tracks
- Relations, item ownership, location and alive/exited/dead status as edges valid from episode N to M, so any past episode can be queried as it was.
- Personality in three layers: the author's core, the current AI-written portrait, and every facet revealed or changed since (with the event that caused it). Nothing is deleted.
- Alerts: a character named in the text but not recorded as present, a dead character appearing, a portrait that is due for a rewrite.
- Extras are auto-registered and promoted when they keep coming back.

## Run
Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and Neo4j 5.

```
cp .env.example .env        # fill in ANTHROPIC_API_KEY and NEO4J_PASSWORD
uv sync
uv run --env-file .env novel-mcp      # MCP server over stdio
cd design && pnpm install && pnpm build && cd ..   # build the web screen (Node 22)
uv run --env-file .env novel-agent    # co-writer web app + API on http://127.0.0.1:8787
uv run --env-file .env pytest         # tests (Neo4j tests skip if no DB)
```

MCP tools: `work`, `character`, `context_for`, `check_draft`, `commit_episode`, `state`. MCP prompt: `review` (per-character self-review checklist).

Before recording, the agent checks every draft: code measures length, phone-friendly style and repetition, and a quick Claude editor pass judges AI-sounding phrases, named emotions and the ending. A hard issue triggers one automatic revision.
The web screen (`design/`, React + Vite) was designed in Figma Make and is served by `novel-agent` once built.
Design notes are in `docs/` (Korean).

## License
MIT. See `LICENSE`.
