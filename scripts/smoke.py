"""MCP 프로토콜로 서버를 띄워 1~3화를 기록해 보는 시연 스크립트.
실행: uv run python scripts/smoke.py [--keep]   (--keep: 만든 작품을 지우지 않고 남김)"""
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

EP1 = ("도윤은 선착장에서 무전기를 고쳤다. 박 선장이 다가와 말을 걸었다. 지안은 멀리서 그 모습을 보았다.", {
    "summary": "도윤이 선착장에서 박 선장을 만나고, 지안은 그를 경계한다", "author": "ai", "picked_by": "author",
    "characters_present": ["도윤", "지안", "박 선장"],
    "new_entities": [{"type": "Character", "name": "박 선장", "note": "선착장의 노인"},
                     {"type": "Item", "name": "낡은 무전기", "owner": "도윤"},
                     {"type": "Location", "name": "선착장"}],
    "events": [{"key": "a", "summary": "도윤이 무전기를 고침", "participants": ["도윤"]}],
    "changes": [{"kind": "relation", "subject": "지안", "object": "도윤", "value": "경계", "trigger": "a"},
                {"kind": "move", "subject": "도윤", "to": "선착장"}],
})
EP2 = ("박 선장은 아이들에게 사탕을 나눠 주었다. 지안은 한 기사 이야기를 들었다.", {
    "summary": "박 선장이 다시 나타나고, 지안은 도윤의 과거를 듣는다", "author": "ai",
    "characters_present": ["지안", "박 선장"],
    "events": [{"key": "a", "summary": "박 선장이 도윤의 과거를 이야기함", "participants": ["박 선장", "지안"]}],
    "facets": [{"char": "박 선장", "text": "아이들 앞에서는 다정함", "type": "reveal"}],
})
EP3 = ("폭풍 속에서 도윤은 고장 원인보다 지안을 먼저 끌어냈다. 그는 무전기를 지안에게 맡겼다.", {
    "summary": "폭풍 속 구조. 도윤이 처음으로 사람을 먼저 챙긴다", "author": "mixed",
    "characters_present": ["도윤", "지안"],
    "events": [{"key": "storm", "summary": "폭풍 속 구조", "participants": ["도윤", "지안"]}],
    "changes": [{"kind": "relation", "subject": "지안", "object": "도윤", "value": "신뢰", "trigger": "storm"},
                {"kind": "item_move", "item": "낡은 무전기", "from": "도윤", "to": "지안", "trigger": "storm"}],
    "facets": [{"char": "도윤", "text": "원인보다 사람을 먼저 챙기기 시작함", "type": "change", "trigger": "storm"}],
})


async def main(keep: bool):
    params = StdioServerParameters(command=sys.executable, args=["-m", "novel_mcp.server"], env=dict(os.environ))
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()

        async def call(tool, **args):
            res = await s.call_tool(tool, args)
            out = json.loads(res.content[0].text)
            print(f"\n## {tool}\n{out['summary']}")
            return out["data"]

        wid = (await call("work", action="create", title="섬의 수리공", genre="현대 판타지", target_eps=50))["work_id"]
        await call("character", action="upsert", work_id=wid, name="도윤", aliases=["한 기사"], tier="main",
                   personality={"core": "말수 적고 꼼꼼함", "speech": "짧은 단답, 존댓말"},
                   arc={"direction": "일만 하던 사람 → 사람 곁에 머무는 사람"}, never=["먼저 사과하지 않음"])
        await call("character", action="upsert", work_id=wid, name="지안", tier="main", personality={"core": "직설적"})
        for ep, (text, ex) in enumerate((EP1, EP2, EP3), 1):
            ctx = await call("context_for", work_id=wid, ep=ep)
            if ep == 3:
                print(ctx.get("context", ""))
            await call("commit_episode", work_id=wid, ep=ep, text=text, extraction=ex)
        await call("context_for", work_id=wid, ep=5)  # 4화 미기록 → 거부되어야 함
        await call("state", work_id=wid, kind="character", ep=3, name="도윤")
        await call("state", work_id=wid, kind="relations", ep=1)
        await call("state", work_id=wid, kind="relations", ep=3)
        await call("state", work_id=wid, kind="items", ep=3)

    if not keep:
        from novel_mcp import graph
        with graph.driver().session() as sess:
            sess.run("MATCH (n {work_id:$w}) DETACH DELETE n", w=wid)


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
