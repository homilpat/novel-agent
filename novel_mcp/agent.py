"""웹소설 공동작가 에이전트.
집필 순서(맥락 → 집필 → 추출 → 기록)는 코드가 지키고, 계획, 집필, 추출은 Claude가 한다.
기록과 조회는 이 프로젝트의 MCP 서버 도구로 한다. 그래서 에이전트 자체가 MCP 도구 사용 예시가 된다."""
import json
import os
import sys
from contextlib import AsyncExitStack
from typing import Literal

import anthropic
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel

from . import presenter

MODEL = os.environ.get("NOVEL_MODEL", "claude-opus-5-5")
AXES = ("사이다", "긴장 축적", "관계", "떡밥 회수", "의외")


class AgentError(Exception):
    """작가에게 그대로 보여 줄 수 있는 문장을 담는다."""


# ---------- Claude 구조화 출력용 모델: 빈 값은 ""로 받고 우리 Extraction 형식으로 바꾼다 ----------
class Option(BaseModel):
    axis_label: Literal["사이다", "긴장 축적", "관계", "떡밥 회수", "의외"]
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


def to_extraction(x: XOut, author: str, picked_by: str) -> dict:
    def clean(d: dict, rename: dict | None = None) -> dict:
        return {(rename or {}).get(k, k): v for k, v in d.items() if v not in ("", None)}

    return {
        "summary": x.summary, "author": author, "picked_by": picked_by,
        "characters_present": x.characters_present,
        "new_entities": [clean(n.model_dump()) for n in x.new_entities],
        "events": [e.model_dump() for e in x.events],
        "changes": [clean(c.model_dump(), {"from_owner": "from"}) for c in x.changes],
        "facets": [clean(f.model_dump()) for f in x.facets],
        "portraits": [p.model_dump() for p in x.portraits],
    }


# ---------- 프롬프트 ----------
SETUP_SYSTEM = """너는 한국 웹소설 공동작가다. 작가가 자유롭게 적은 작품 구상을 작품 정보와 인물 목록으로 정리한다.
- title이 없으면 구상에 어울리는 제목을 짓는다. 목표 화 수 언급이 없으면 100. genre는 한국 웹소설 장르 이름(예: 로맨스 판타지, 회귀물).
- logline: 한 문장 소개.
- 작가가 언급한 인물은 by_author=true. 작가가 적은 내용만 정리하고 성격이나 사연을 지어내지 않는다. 적지 않은 칸은 "".
  주인공과 중심 인물은 main, 나머지는 support.
- 구상으로 볼 때 이야기 초반에 꼭 필요한데 작가가 적지 않은 인물(조력자, 적대자 등)이 있으면 0~3명까지 추가한다.
  추가한 인물은 by_author=false, tier는 support. 이름, core(성격), speech(말투), arc_direction(성장 방향)을 채운다.
- never: 그 인물이 절대 하지 않을 행동. 작가가 말한 것만, 없으면 빈 목록."""


PLAN_SYSTEM = """너는 한국 웹소설 공동작가다. 주어진 맥락을 읽고 다음 화 전개 선택지를 만든다.
- 선택지마다 방향이 겹치지 않게 한다. 방향은 사이다(바로 해소), 긴장 축적, 관계(인물 사이 변화), 떡밥 회수, 의외 중 하나다.
- 맥락에 있는 인물의 성격, 하지 않는 행동, 현재 관계, 소지품, 생사와 모순되지 않게 한다.
- summary는 두 문장 이내. new_elements는 새로 등장할 인물, 소품, 장소 이름(없으면 빈 목록)."""

WRITE_SYSTEM = """너는 한국 웹소설 공동작가다. 맥락과 작가가 고른 전개로 한 화를 쓴다.
- 분량: 공백 포함 4,500~5,500자.
- 모바일 웹소설 문체: 한 문단은 1~3문장, 대사는 따로 줄을 바꾼다. 긴 설명문을 피한다.
- 감정을 "슬펐다"처럼 직접 말하지 말고 행동, 대사, 감각으로 보여 준다. 번역투를 쓰지 않는다.
- 인물의 성격, 말투, 하지 않는 행동, 현재 관계, 소지품, 위치, 생사를 맥락과 모순되지 않게 지킨다.
- 마지막 장면은 다음 화가 궁금해지는 지점에서 끊는다. 교훈이나 정리로 끝내지 않는다.
- 본문만 출력한다. 제목, 화 번호, 해설, 머리말을 붙이지 않는다."""

EXTRACT_SYSTEM = """너는 웹소설 기록 담당이다. 방금 쓴 본문에서 기록할 사실을 뽑는다. 본문에 없는 내용은 만들지 않는다.
- 인물, 소품, 장소는 아래 등록된 이름 그대로 쓴다. 처음 나온 것만 new_entities에 넣는다(소품의 첫 소유자는 owner, 없으면 "").
- characters_present: 이번 화에 실제로 등장하거나 대사가 있는 인물 전부. 회상 속 언급만 된 인물은 빼도 된다.
- events: 중요한 사건만 2~5개. key는 a, b, c처럼 짧게. causes에는 원인이 된 같은 화 사건 key.
- changes: 관계가 바뀌면 relation(subject가 object를 어떻게 여기는지 value에 한두 단어), 소품이 넘어가면 item_move(item, to, from_owner),
  인물이 장소를 옮기면 move(subject, to), 퇴장이나 사망이나 복귀면 status(value는 exited, dead, active),
  이번 화 사건으로 인물의 비중이 확실히 바뀌면 role(subject, value는 main, support, extra. 예: 단역이 중심 인물로 떠오름, 주연이 이야기에서 물러남). 쓰지 않는 칸은 "".
- facets: 처음 드러난 성격의 면은 reveal, 사건 때문에 실제로 달라진 면은 change(change는 trigger에 사건 key 필수, reveal은 "").
- portraits: 아래 "인물상 정리 대상"에 있는 인물만, 지금까지의 성격과 변화를 녹여 현재 인물상을 3~4문장으로 쓴다. 옛 면을 지우지 말고 녹인다. 대상이 없으면 빈 목록.
- summary: 이번 화 줄거리 한두 문장."""


def _check(msg):
    if msg.stop_reason == "refusal":
        raise AgentError("이 전개로는 글을 쓸 수 없었어요. 다른 선택지를 골라 주세요.")
    if msg.stop_reason == "max_tokens":
        raise AgentError("글이 너무 길어져 중간에 끊겼어요. 다시 시도해 주세요.")


class ClaudeLLM:
    """Claude API 호출만 맡는다. 테스트에서는 같은 메서드를 가진 가짜로 바꾼다."""

    def __init__(self):
        self._c = None

    @property
    def client(self):
        if self._c is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise AgentError("Claude API 키가 없어요. .env 파일의 ANTHROPIC_API_KEY에 키를 넣고 다시 켜 주세요.")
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
            messages=[{"role": "user", "content": f"{context}\n\n선택지를 정확히 {n}개 만들어 줘."}],
            output_format=Options,
        )
        _check(msg)
        return [o.model_dump() for o in msg.parsed_output.options][:n]

    async def write(self, context: str, direction: str, on_text=None) -> str:
        async with self.client.messages.stream(
            model=MODEL, max_tokens=32000, output_config={"effort": "medium"}, system=WRITE_SYSTEM,
            messages=[{"role": "user", "content": f"{context}\n\n[작가가 고른 전개]\n{direction}"}],
        ) as stream:
            if on_text:
                async for t in stream.text_stream:
                    await on_text(t)
            msg = await stream.get_final_message()
        _check(msg)
        return "".join(b.text for b in msg.content if b.type == "text").strip()

    async def extract(self, context: str, text: str, names: list[str], portrait_due: list[str]) -> XOut:
        user = (f"[등록된 이름]\n{', '.join(names) or '없음'}\n\n[인물상 정리 대상]\n{', '.join(portrait_due) or '없음'}\n\n"
                f"[집필 맥락]\n{context}\n\n[본문]\n{text}")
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
        self.plans: dict[str, dict] = {}          # 작품별 마지막으로 낸 선택지
        self.portrait_due: dict[str, list[str]] = {}

    async def call(self, tool: str, **args) -> dict:
        res = await self.session.call_tool(tool, args)
        out = json.loads(res.content[0].text)
        if not out["data"].get("ok", False):
            raise AgentError(out["summary"])
        return out

    async def setup(self, text: str) -> dict:
        """자연어 구상 → 작품과 인물 등록. AI가 덧붙인 인물은 승인 대기로 돌려준다."""
        if not text.strip():
            raise AgentError("어떤 이야기인지 자유롭게 적어 주세요.")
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
                pending.append({"key": r["data"]["id"], "label": f"AI가 추가한 인물: {c.name} ({presenter.tier_label(c.tier)})"
                                                                + (f" - {c.core}" if c.core else "")})
        if mine:
            lines.append("등록한 인물: " + ", ".join(mine))
        if added:
            lines.append("이야기에 필요해 보여 AI가 추가한 인물: " + ", ".join(added) + ". 확인 후 승인하거나 거절해 주세요.")
        return {"work_id": w, "title": x.title, "target_eps": max(1, x.target_eps), "summary": "\n".join(lines), "pending": pending}

    async def plan(self, w: str) -> dict:
        info = (await self.call("work", action="get", work_id=w))["data"]
        ep = info["last_ep"] + 1
        ctx = (await self.call("context_for", work_id=w, ep=ep))["data"]["context"]
        n = 5 if ep == 1 else 3  # shortcut: 분기점 판단(plan_next) 전까지 1화만 분기점으로 봄
        options = await self.llm.plan(ctx, n)
        self.plans[w] = {"ep": ep, "options": options}
        return {"ep": ep, "options": options}

    async def write_episode(self, w: str, ep: int, option_index: int | None = None, custom: str | None = None,
                            emit=None) -> dict:
        """emit가 있으면 진행 상황을 흘려보낸다: 본문 조각(text), 단계(phase)."""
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
            raise AgentError("고른 선택지를 찾지 못했어요. 다음 화 준비를 다시 눌러 주세요.")
        ctx = (await self.call("context_for", work_id=w, ep=ep))["data"]["context"]
        await send({"type": "phase", "phase": "writing"})
        text = await self.llm.write(ctx, direction, on_text=(lambda t: send({"type": "text", "delta": t})) if emit else None)
        await send({"type": "phase", "phase": "recording"})
        names = [c["name"] for c in (await self.call("work", action="get", work_id=w))["data"]["characters"]]
        x = await self.llm.extract(ctx, text, names, self.portrait_due.get(w, []))
        out = (await self.call("commit_episode", work_id=w, ep=ep, text=text,
                               extraction=to_extraction(x, author="ai", picked_by="author")))["data"]
        self.portrait_due[w] = [d["name"] for d in out.get("portrait_due", [])]
        self.plans.pop(w, None)
        return {"ep": ep, "text": text, "summary": presenter.commit_happened(out),
                "checks": presenter.commit_checks(out), "pending": presenter.commit_pending(out)}


async def open_agent(stack: AsyncExitStack, llm=None) -> NovelAgent:
    """같은 컴퓨터에서 MCP 서버를 표준 입출력으로 띄우고 연결한다."""
    params = StdioServerParameters(command=sys.executable, args=["-m", "novel_mcp.server"], env=dict(os.environ))
    r, w = await stack.enter_async_context(stdio_client(params))
    session = await stack.enter_async_context(ClientSession(r, w))
    await session.initialize()
    return NovelAgent(session, llm or ClaudeLLM())
