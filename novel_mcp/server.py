"""MCP 도구 정의. 입력 검증 → graph 호출 → presenter 문장. Cypher와 문장 만들기는 여기서 하지 않는다."""
import sys
import traceback
from typing import Literal

from mcp.server.fastmcp import FastMCP
from neo4j.exceptions import AuthError, ServiceUnavailable
from pydantic import ValidationError

from . import graph, presenter
from .graph import Rejected
from .schema import Extraction

mcp = FastMCP(
    "novel",
    instructions=(
        "웹소설 연재를 돕는 기록관입니다. 집필 순서: context_for로 맥락 받기 → 본문 쓰기 → "
        "commit_episode로 그 화 기록. 직전 화를 기록하지 않으면 다음 화 맥락을 받을 수 없습니다. "
        "모든 도구는 summary와 data를 돌려줍니다. 작가에게는 summary만 그대로 보여 주고, data는 다음 호출에만 쓰세요."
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
    """작품 만들기(create: title, genre, target_eps, logline) 또는 조회(get: work_id)."""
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
    """인물 등록, 수정(upsert) 또는 조회(get). 이름으로 찾아서 있으면 넘긴 항목만 고친다.
    personality: {core, inner, situational: [{when, behavior}], speech, charm_points: []}
    arc: {lie, truth, direction}. backstory: [{when, event, shaped}]. never: 이 인물이 절대 하지 않는 행동 목록.
    origin: 작가가 정한 값이면 author, AI가 추정해 채운 값이면 ai."""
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
    """ep화를 쓰기 전에 부른다. 최근 흐름, 등장 예정 인물의 그 시점 상태, 관계, 소지품을 맥락 글로 돌려준다.
    characters를 안 주면 직전 화 등장인물을 쓴다. 직전 화가 기록되지 않았으면 거부된다."""
    def fn():
        d = graph.context_data(work_id, ep, characters)
        return f"{ep}화 집필 맥락을 준비했어요.", {"context": presenter.context(d)}

    return _run("context_for", work_id, fn)


@mcp.tool()
def commit_episode(work_id: str, ep: int, text: str, extraction: dict) -> dict:
    """한 화를 다 쓴 뒤 반드시 부른다. text는 본문 전체. 인물, 소품, 장소는 이름이나 별칭으로 적는다.
    extraction 예:
    {"summary": "지안이 사진을 공개한다", "author": "ai", "picked_by": "author",
     "characters_present": ["도윤", "지안", "박 선장"],
     "new_entities": [{"type": "Character", "name": "박 선장", "note": "선착장 노인"},
                      {"type": "Item", "name": "방수 칩", "owner": "도윤"}, {"type": "Location", "name": "선착장"}],
     "events": [{"key": "a", "summary": "지안이 사진 공개", "type": "폭로", "participants": ["지안"], "causes": []}],
     "changes": [{"kind": "relation", "subject": "도윤", "object": "지안", "value": "동료", "trigger": "a"},
                 {"kind": "item_move", "item": "방수 칩", "from": "도윤", "to": "강모"},
                 {"kind": "move", "subject": "도윤", "to": "선착장"},
                 {"kind": "status", "subject": "박 선장", "value": "dead"}],
     "facets": [{"char": "해숙", "text": "불안하면 더 친절해짐", "type": "reveal"},
                {"char": "도윤", "text": "사람을 먼저 챙김", "type": "change", "trigger": "a"}]}
    author: ai, human, mixed. picked_by: author, ai. status 값: active(복귀), exited, dead.
    type이 change인 면에는 trigger(이번 화 사건 key)가 꼭 필요하다.
    portraits(선택): [{"char": "도윤", "text": "지금까지의 변화를 녹여 쓴 현재 인물 묘사 몇 줄"}].
    결과에 인물상 정리 권고가 나오면 다음 기록 때 portraits로 다시 써서 넣는다. 옛 면을 지우지 말고 녹여 쓴다."""
    def fn():
        ex = Extraction.model_validate(extraction)
        out = graph.commit_episode(work_id, ep, text, ex)
        return presenter.commit(out), out

    return _run("commit_episode", work_id, fn)


@mcp.tool()
def state(work_id: str, kind: Literal["character", "relations", "items"], ep: int, name: str = "") -> dict:
    """ep화가 끝난 시점의 상태 조회. character(name 필요): 성격과 그 화까지의 성장 기록, 위치, 생사.
    relations: 인물 사이 관계. items: 소품별 소유자."""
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
