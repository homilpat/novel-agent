"""Co-writer agent for serialized web fiction.
Code keeps the order (context → write → extract → record); Claude does the planning, writing and extraction.
All recording and lookups go through this project's MCP server tools, so the agent is itself an MCP client example."""
import json
import os
import sys
from contextlib import AsyncExitStack
from typing import Literal

import anthropic
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel

from . import draft, graph, presenter

MODEL = os.environ.get("NOVEL_MODEL", "claude-opus-5-5")


class AgentError(Exception):
    """Holds a sentence that can be shown to the author as is."""


# ---------- Models for Claude structured output: empty values come as "" and are converted to our Extraction ----------
class Option(BaseModel):
    axis_label: Literal["Payoff", "Rising tension", "Relationship", "Foreshadowing payoff", "Twist"]
    title: str
    summary: str
    new_elements: list[str]


class Options(BaseModel):
    options: list[Option]


class XNew(BaseModel):
    type: Literal["Character", "Item", "Location"]
    name: str
    note: str
    owner: str


class XEvent(BaseModel):
    key: str
    summary: str
    type: str
    participants: list[str]
    causes: list[str]


class XChange(BaseModel):
    kind: Literal["relation", "item_move", "move", "status", "role"]
    subject: str
    object: str
    item: str
    to: str
    from_owner: str
    value: str
    trigger: str


class XFacet(BaseModel):
    char: str
    text: str
    type: Literal["reveal", "change"]
    trigger: str


class XPortrait(BaseModel):
    char: str
    text: str


class XOut(BaseModel):
    summary: str
    characters_present: list[str]
    characters_mentioned: list[str]
    new_entities: list[XNew]
    events: list[XEvent]
    changes: list[XChange]
    facets: list[XFacet]
    portraits: list[XPortrait]


class XChar(BaseModel):
    name: str
    tier: Literal["main", "support", "extra"]
    by_author: bool
    core: str
    inner: str
    speech: str
    arc_direction: str
    never: list[str]


class XSetup(BaseModel):
    title: str
    genre: str
    target_eps: int
    logline: str
    characters: list[XChar]


class XJudge(BaseModel):
    ai_phrases: list[str]
    telling: list[str]
    weak_ending: bool
    ending_note: str


def to_extraction(x: XOut, author: str, picked_by: str) -> dict:
    def clean(d: dict, rename: dict | None = None) -> dict:
        return {(rename or {}).get(k, k): v for k, v in d.items() if v not in ("", None)}

    return {
        "summary": x.summary, "author": author, "picked_by": picked_by,
        "characters_present": x.characters_present,
        "characters_mentioned": x.characters_mentioned,
        "new_entities": [clean(n.model_dump()) for n in x.new_entities],
        "events": [e.model_dump() for e in x.events],
        "changes": [clean(c.model_dump(), {"from_owner": "from"}) for c in x.changes],
        "facets": [clean(f.model_dump()) for f in x.facets],
        "portraits": [p.model_dump() for p in x.portraits],
    }


# ---------- Prompts ----------
SETUP_SYSTEM = """You are a co-writer for serialized web fiction. Turn the author's free-form pitch into story details and a cast list.
- If there is no title, invent one that fits the pitch. If no episode count is mentioned, use 100. genre: a short web fiction genre name (e.g. romance fantasy, regression fantasy, cultivation).
- logline: one sentence.
- Characters the author mentions get by_author=true. Only organize what the author wrote; do not invent personality or backstory. Leave unwritten fields "".
  The protagonist and central characters are main, the rest support.
- If the pitch clearly needs characters for the opening arc that the author did not mention (an ally, an antagonist, ...), add 0 to 3 of them.
  Added characters get by_author=false and tier support. Fill in name, core (personality), speech (voice) and arc_direction (growth direction).
- never: things the character would never do. Only what the author said; otherwise an empty list.
- Write everything in English."""


PLAN_SYSTEM = """You are a co-writer for serialized web fiction. Read the context and propose directions for the next episode.
- Each option takes a different direction: Payoff (immediate satisfying resolution), Rising tension, Relationship (a shift between characters), Foreshadowing payoff, or Twist.
- Stay consistent with each character's personality, things they never do, current relationships, items held, and whether they are alive.
- summary: at most two sentences. new_elements: names of characters, items or places that would newly appear (empty list if none).
- Write in English."""

WRITE_SYSTEM = """You are a co-writer for serialized web fiction. Write one episode from the context and the direction the author picked.
- Length: 2,000 to 2,500 words.
- Web serial style for phone screens: paragraphs of 1 to 3 sentences, each line of dialogue on its own line, no long exposition.
- Show emotion through action, dialogue and the senses instead of naming it ("she was sad").
- Keep each character's personality, voice, things they never do, relationships, items held, location and alive status consistent with the context.
- End the last scene at a point that makes readers want the next episode. Do not end on a lesson or a recap.
- Output only the episode text in English, as plain prose. No title, episode number, notes, preface or markdown; use *asterisks* only for a character's inner thoughts, and a line with *** for a scene break."""

EXTRACT_SYSTEM = """You keep the records for a serialized web fiction story. Extract the facts to record from the episode just written. Never add anything that is not in the text.
- Use the registered names below exactly. Put only first appearances in new_entities (an item's first holder goes in owner, otherwise "").
- characters_present: every character who actually appears or speaks in this episode.
- characters_mentioned: registered characters who are only talked about, remembered or named (including the dead), but do not appear.
- events: only the important ones, 2 to 5. key: short, like a, b, c. causes: keys of events in this episode that caused it.
- changes: when a relationship shifts, relation (value: one or two words for how subject now sees object); when an item changes hands, item_move (item, to, from_owner);
  when a character goes somewhere, move (subject, to); when a character leaves, dies or returns, status (value exited, dead or active);
  when this episode clearly changes a character's weight in the story, role (subject, value main, support or extra; e.g. a minor character becomes central, a lead steps out of the story). Unused fields are "".
- facets: a trait shown for the first time is reveal; a trait that actually changed because of an event is change (change needs the event key in trigger; reveal uses "").
- portraits: only for characters listed under "Portrait rewrite due": write who they are now in 3 to 4 sentences, folding in their personality and changes so far. Fold old traits in instead of dropping them. Empty list if none are due.
- summary: the episode's plot in one or two sentences.
- Write everything in English."""

JUDGE_SYSTEM = """You are an editor for serialized web fiction. Read the episode and report only clear problems, judging in context.
- ai_phrases: phrases readers commonly recognize as AI-written clichés (e.g. "a testament to", "a flicker of", "the weight of",
  "a breath she didn't know she was holding"). Copy each one exactly as it appears in the text. Empty if none.
- telling: up to 3 exact quotes from the text where an emotion is named instead of shown through action, dialogue or the senses. Empty if none.
- weak_ending: true only if the last scene wraps things up, moralizes or resolves everything, leaving readers no reason to open the next episode.
- ending_note: if weak_ending, one short sentence saying why; otherwise ""."""

REVISE_SYSTEM = """You are a co-writer for serialized web fiction. Revise the episode to fix the listed problems.
- Keep the plot, scenes, names and facts; change only what the problems need.
- Keep each character consistent with the context: personality, voice, things they never do, relationships, items, alive status.
- Output the full revised episode text in English only. No notes."""


def spent() -> float:
    """Dollars spent on the Claude API so far, kept in the graph so every server instance shares one demo budget."""
    rec = graph.driver().execute_query("MATCH (m:DemoSpend {id: 'demo'}) RETURN coalesce(m.usd, 0.0) AS usd").records
    return rec[0]["usd"] if rec else 0.0


def _record(usage):
    # shortcut: Claude Opus 5.5 list prices ($4 in / $20 out per million, cache write 1.25x, read 0.1x); update if NOVEL_MODEL changes
    cost = (usage.input_tokens * 4 + (usage.cache_creation_input_tokens or 0) * 5
            + (usage.cache_read_input_tokens or 0) * 0.4 + usage.output_tokens * 20) / 1_000_000
    try:
        graph.driver().execute_query("MERGE (m:DemoSpend {id: 'demo'}) SET m.usd = coalesce(m.usd, 0.0) + $c", c=cost)
    except Exception as e:  # never lose a written episode over the spend counter
        print(f"spend not recorded: {e}", file=sys.stderr)


def _check(msg):
    _record(msg.usage)
    if msg.stop_reason == "refusal":
        raise AgentError("This direction could not be written. Please pick another option.")
    if msg.stop_reason == "max_tokens":
        raise AgentError("The episode ran too long and was cut off. Please try again.")


class ClaudeLLM:
    """Only makes Claude API calls. Tests swap in a fake with the same methods."""

    def __init__(self):
        self._c = None

    @property
    def client(self):
        if self._c is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise AgentError("No Claude API key is set. Put your key in ANTHROPIC_API_KEY in the .env file and restart.")
            self._c = anthropic.AsyncAnthropic()
        return self._c

    async def setup(self, text: str) -> XSetup:
        msg = await self.client.messages.parse(
            model=MODEL, max_tokens=8000, output_config={"effort": "low"}, system=SETUP_SYSTEM,
            messages=[{"role": "user", "content": text}], output_format=XSetup,
        )
        _check(msg)
        return msg.parsed_output

    async def plan(self, context: str, n: int) -> list[dict]:
        msg = await self.client.messages.parse(
            model=MODEL, max_tokens=8000, output_config={"effort": "low"}, system=PLAN_SYSTEM,
            messages=[{"role": "user", "content": f"{context}\n\nPropose exactly {n} options."}],
            output_format=Options,
        )
        _check(msg)
        return [o.model_dump() for o in msg.parsed_output.options][:n]

    async def write(self, context: str, direction: str, on_text=None) -> str:
        async with self.client.messages.stream(
            model=MODEL, max_tokens=32000, output_config={"effort": "medium"}, system=WRITE_SYSTEM,
            messages=[{"role": "user", "content": f"{context}\n\n[Direction picked by the author]\n{direction}"}],
        ) as stream:
            if on_text:
                async for t in stream.text_stream:
                    await on_text(t)
            msg = await stream.get_final_message()
        _check(msg)
        return "".join(b.text for b in msg.content if b.type == "text").strip()

    async def judge(self, text: str) -> XJudge:
        msg = await self.client.messages.parse(
            model=MODEL, max_tokens=4000, output_config={"effort": "low"}, system=JUDGE_SYSTEM,
            messages=[{"role": "user", "content": text}], output_format=XJudge,
        )
        _check(msg)
        return msg.parsed_output

    async def revise(self, context: str, text: str, problems: list[str], on_text=None) -> str:
        user = f"{context}\n\n[Problems to fix]\n" + "\n".join(f"- {p}" for p in problems) + f"\n\n[Episode text]\n{text}"
        async with self.client.messages.stream(
            model=MODEL, max_tokens=32000, output_config={"effort": "low"}, system=REVISE_SYSTEM,
            messages=[{"role": "user", "content": user}],
        ) as stream:
            if on_text:
                async for t in stream.text_stream:
                    await on_text(t)
            msg = await stream.get_final_message()
        _check(msg)
        return "".join(b.text for b in msg.content if b.type == "text").strip()

    async def extract(self, context: str, text: str, names: list[str], portrait_due: list[str]) -> XOut:
        user = (f"[Registered names]\n{', '.join(names) or 'none'}\n\n[Portrait rewrite due]\n{', '.join(portrait_due) or 'none'}\n\n"
                f"[Writing context]\n{context}\n\n[Episode text]\n{text}")
        msg = await self.client.messages.parse(
            model=MODEL, max_tokens=16000, output_config={"effort": "medium"}, system=EXTRACT_SYSTEM,
            messages=[{"role": "user", "content": user}], output_format=XOut,
        )
        _check(msg)
        return msg.parsed_output


class NovelAgent:
    def __init__(self, session: ClientSession, llm):
        self.session = session
        self.llm = llm
        self.plans: dict[str, dict] = {}          # last options offered, per story
        self.portrait_due: dict[str, list[str]] = {}

    async def call(self, tool: str, **args) -> dict:
        res = await self.session.call_tool(tool, args)
        out = json.loads(res.content[0].text)
        if not out["data"].get("ok", False):
            raise AgentError(out["summary"])
        return out

    async def setup(self, text: str) -> dict:
        """Free-form pitch → story and cast. Characters the AI added come back as pending approval."""
        if not text.strip():
            raise AgentError("Tell me about the story you want to write.")
        x = await self.llm.setup(text)
        out = await self.call("work", action="create", title=x.title, genre=x.genre,
                              target_eps=max(1, x.target_eps), logline=x.logline)
        w = out["data"]["work_id"]
        lines, mine, added, pending = [out["summary"]], [], [], []
        for c in x.characters:
            personality = {k: v for k, v in (("core", c.core), ("inner", c.inner), ("speech", c.speech)) if v}
            r = await self.call("character", action="upsert", work_id=w, name=c.name, tier=c.tier,
                                personality=personality or None,
                                arc={"direction": c.arc_direction} if c.arc_direction else None,
                                never=c.never or None, origin="author" if c.by_author else "ai")
            if c.by_author:
                mine.append(c.name)
            else:
                added.append(c.name)
                pending.append({"key": r["data"]["id"], "label": f"Added by AI: {c.name} ({presenter.tier_label(c.tier)})"
                                                                + (f" - {c.core}" if c.core else "")})
        if mine:
            lines.append("Characters added: " + ", ".join(mine))
        if added:
            lines.append("The AI also added characters the story seems to need: " + ", ".join(added) + ". Please approve or reject them.")
        return {"work_id": w, "title": x.title, "target_eps": max(1, x.target_eps), "summary": "\n".join(lines), "pending": pending}

    async def plan(self, w: str) -> dict:
        info = (await self.call("work", action="get", work_id=w))["data"]
        ep = info["last_ep"] + 1
        ctx = (await self.call("context_for", work_id=w, ep=ep))["data"]["context"]
        n = 5 if ep == 1 else 3  # shortcut: until turning-point detection (plan_next) exists, only episode 1 counts as one
        options = await self.llm.plan(ctx, n)
        self.plans[w] = {"ep": ep, "options": options}
        return {"ep": ep, "options": options}

    async def write_episode(self, w: str, ep: int, option_index: int | None = None, custom: str | None = None,
                            emit=None) -> dict:
        """With emit, streams progress: text pieces (text) and stages (phase)."""
        async def send(ev):
            if emit:
                await emit(ev)
        plan = self.plans.get(w)
        if custom:
            direction = custom
        elif plan and plan["ep"] == ep and option_index is not None and 0 <= option_index < len(plan["options"]):
            o = plan["options"][option_index]
            direction = f"{o['title']}: {o['summary']}"
        else:
            raise AgentError("The picked option could not be found. Please prepare the next episode again.")
        ctx = (await self.call("context_for", work_id=w, ep=ep))["data"]["context"]
        await send({"type": "phase", "phase": "writing"})
        text = await self.llm.write(ctx, direction, on_text=(lambda t: send({"type": "text", "delta": t})) if emit else None)
        stream_text = (lambda t: send({"type": "text", "delta": t})) if emit else None

        async def check(text):
            """Code measures (MCP check_draft) plus the AI editor's judgment."""
            measured = (await self.call("check_draft", work_id=w, ep=ep, text=text))["data"]["issues"]
            j = await self.llm.judge(text)
            return measured + draft.judged(j.ai_phrases, j.telling, j.weak_ending, j.ending_note, text)

        await send({"type": "phase", "phase": "checking"})
        issues = await check(text)
        if any(i["hard"] for i in issues):
            # one revision only: a second pass costs another minute and rarely fixes what the first could not
            await send({"type": "phase", "phase": "revising"})
            text = await self.llm.revise(ctx, text, [presenter.draft_issue(i) for i in issues if i["hard"]], on_text=stream_text)
            issues = await check(text)
        await send({"type": "phase", "phase": "recording"})
        names = [c["name"] for c in (await self.call("work", action="get", work_id=w))["data"]["characters"]]
        x = await self.llm.extract(ctx, text, names, self.portrait_due.get(w, []))
        out = (await self.call("commit_episode", work_id=w, ep=ep, text=text,
                               extraction=to_extraction(x, author="ai", picked_by="author")))["data"]
        self.portrait_due[w] = [d["name"] for d in out.get("portrait_due", [])]
        self.plans.pop(w, None)
        return {"ep": ep, "text": text, "summary": presenter.commit_happened(out),
                "checks": [presenter.draft_issue(i) for i in issues if i["code"] != "departed_appears"] + presenter.commit_checks(out), "pending": presenter.commit_pending(out)}


async def open_agent(stack: AsyncExitStack, llm=None) -> NovelAgent:
    """Starts the MCP server on this machine over stdio and connects to it."""
    params = StdioServerParameters(command=sys.executable, args=["-m", "novel_mcp.server"], env=dict(os.environ))
    r, w = await stack.enter_async_context(stdio_client(params))
    session = await stack.enter_async_context(ClientSession(r, w))
    await session.initialize()
    return NovelAgent(session, llm or ClaudeLLM())
