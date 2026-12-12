"""MCP tool definitions. Validate input → call graph → presenter sentence. No Cypher and no wording here."""
import sys
import traceback
from typing import Literal

from mcp.server.fastmcp import FastMCP
from neo4j.exceptions import AuthError, ServiceUnavailable
from pydantic import ValidationError

from . import draft, graph, presenter
from .graph import Rejected
from .schema import Extraction

mcp = FastMCP(
    "novel",
    instructions=(
        "Record keeper for serialized web fiction. Writing loop: get context with context_for → write the episode → "
        "check it with check_draft and fix the hard issues (the review prompt gives a per-character checklist) → "
        "record it with commit_episode. The next episode's context is refused until the previous episode is recorded. "
        "Every tool returns summary and data. Show the author only the summary as is; use data only for later calls."
    ),
)


def _run(tool: str, work_id: str, fn) -> dict:
    try:
        summary, data = fn()
        ok = True
    except Rejected as e:
        summary, data, ok = presenter.rejected(e.code, e.params), {"ok": False, "reason": e.code, **e.params}, False
    except ValidationError as e:
        summary, data, ok = presenter.validation(e), {"ok": False, "errors": e.errors(include_url=False)}, False
    except (ServiceUnavailable, AuthError):
        traceback.print_exc(file=sys.stderr)
        return {"summary": presenter.DB_DOWN, "data": {"ok": False}}
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return {"summary": presenter.UNKNOWN_ERROR, "data": {"ok": False}}
    if work_id:
        try:
            graph.log_call(work_id, tool, summary.splitlines()[0])
        except Exception:
            traceback.print_exc(file=sys.stderr)
    return {"summary": summary, "data": {"ok": ok, **data} if ok else data}


@mcp.tool()
def work(
    action: Literal["create", "get"],
    work_id: str = "",
    title: str = "",
    genre: str = "",
    target_eps: int = 100,
    logline: str = "",
) -> dict:
    """Create a story (create: title, genre, target_eps, logline) or look one up (get: work_id)."""
    def fn():
        if action == "create":
            if not title:
                raise Rejected("need_title")
            d = graph.create_work(title, genre, target_eps, logline)
            return presenter.work_created(d), d
        d = graph.get_work(work_id)
        return presenter.work(d), d

    return _run("work", work_id, fn)


@mcp.tool()
def character(
    action: Literal["upsert", "get"],
    work_id: str,
    name: str,
    aliases: list[str] | None = None,
    tier: Literal["main", "support", "extra"] | None = None,
    personality: dict | None = None,
    arc: dict | None = None,
    backstory: list[dict] | None = None,
    never: list[str] | None = None,
    origin: Literal["author", "ai"] = "author",
) -> dict:
    """Add or update a character (upsert) or look one up (get). Found by name; only the given fields change.
    tier: main (lead), support, extra (minor). A tier change is recorded as of the last recorded episode.
    personality: {core, inner, situational: [{when, behavior}], speech, charm_points: []}
    arc: {lie, truth, direction}. backstory: [{when, event, shaped}]. never: things this character would never do.
    origin: author if the author decided the values, ai if an AI inferred them."""
    def fn():
        if not name:
            raise Rejected("need_name")
        if action == "get":
            c = graph.get_character(work_id, name)
            return presenter.character(c), c
        fields = {k: v for k, v in dict(tier=tier, personality=personality, arc=arc, backstory=backstory, never=never).items() if v is not None}
        d = graph.upsert_character(work_id, name, fields, aliases or [], origin)
        return presenter.character_saved(d), d

    return _run("character", work_id, fn)


@mcp.tool()
def context_for(work_id: str, ep: int, characters: list[str] | None = None) -> dict:
    """Call before writing episode ep. Returns the writing context: recent episodes, and the likely cast with their
    state as of the previous episode, relationships and items. Without characters, uses the active leads plus the
    previous episode's cast. Refused if the previous episode has not been recorded."""
    def fn():
        d = graph.context_data(work_id, ep, characters)
        return f"Prepared the writing context for episode {ep}.", {"context": presenter.context(d)}

    return _run("context_for", work_id, fn)


@mcp.tool()
def check_draft(work_id: str, ep: int, text: str) -> dict:
    """Call on a finished draft before commit_episode. Measures what code checks reliably: length (2,000 to 2,500
    words), phone-friendly sentences and paragraphs, repeated wording, and characters who are dead or out of the story
    being named. Judgment calls (AI-sounding clichés, named emotions, a weak ending) are yours: use the review prompt.
    Revise the hard issues before recording."""
    def fn():
        issues = draft.check(text, graph.departed(work_id, ep))
        return presenter.draft(issues), {"issues": issues}

    return _run("check_draft", work_id, fn)


@mcp.prompt()
def review(work_id: str, ep: int) -> str:
    """Self-review checklist for a draft of episode ep: each character's personality, voice and never-does."""
    try:
        return presenter.checklist(graph.context_data(work_id, ep, None))
    except Rejected as e:
        return presenter.rejected(e.code, e.params)


@mcp.tool()
def commit_episode(work_id: str, ep: int, text: str, extraction: dict) -> dict:
    """Always call after finishing an episode. text is the full episode. Refer to characters, items and places by
    name or alias. Example extraction:
    {"summary": "Mira exposes the photo", "author": "ai", "picked_by": "author",
     "characters_present": ["Dorian", "Mira", "Captain Park"], "characters_mentioned": ["Hazel"],
     "new_entities": [{"type": "Character", "name": "Captain Park", "note": "old man at the pier"},
                      {"type": "Item", "name": "waterproof chip", "owner": "Dorian"}, {"type": "Location", "name": "the pier"}],
     "events": [{"key": "a", "summary": "Mira exposes the photo", "type": "reveal", "participants": ["Mira"], "causes": []}],
     "changes": [{"kind": "relation", "subject": "Dorian", "object": "Mira", "value": "ally", "trigger": "a"},
                 {"kind": "item_move", "item": "waterproof chip", "from": "Dorian", "to": "Kang"},
                 {"kind": "move", "subject": "Dorian", "to": "the pier"},
                 {"kind": "status", "subject": "Captain Park", "value": "dead"},
                 {"kind": "role", "subject": "Captain Park", "value": "support"}],
     "facets": [{"char": "Hazel", "text": "grows kinder when anxious", "type": "reveal"},
                {"char": "Dorian", "text": "now puts people first", "type": "change", "trigger": "a"}]}
    author: ai, human, mixed. picked_by: author, ai. status: active (returns), exited, dead.
    role: main, support, extra, only when the character's weight in the story clearly changes.
    A facet of type change needs a trigger (an event key from this episode).
    portraits (optional): [{"char": "Dorian", "text": "a few lines describing who he is now, folding in past changes"}].
    When the result asks for a portrait rewrite, send portraits next time. Fold old traits in rather than dropping them."""
    def fn():
        ex = Extraction.model_validate(extraction)
        out = graph.commit_episode(work_id, ep, text, ex)
        return presenter.commit(out), out

    return _run("commit_episode", work_id, fn)


@mcp.tool()
def state(work_id: str, kind: Literal["character", "relations", "items"], ep: int, name: str = "") -> dict:
    """State as of the end of episode ep. character (needs name): personality, growth up to that episode, role,
    location, alive or not. relations: relationships between characters. items: who holds each item."""
    def fn():
        if kind == "character":
            if not name:
                raise Rejected("need_name")
            c = graph.get_character(work_id, name, ep)
            return presenter.character(c), c
        if kind == "relations":
            rows = graph.relations_at(work_id, ep)
            return presenter.relations(rows, ep), {"relations": rows}
        rows = graph.items_at(work_id, ep)
        return presenter.items(rows, ep), {"items": rows}

    return _run("state", work_id, fn)


def main():
    mcp.run()


if __name__ == "__main__":
    main()
