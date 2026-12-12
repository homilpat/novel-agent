"""Demo script: starts the server over the MCP protocol and records episodes 1-3.
Run: uv run python scripts/smoke.py [--keep]   (--keep: keep the created work instead of deleting it)"""
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

EP1 = ("Doyun fixed the radio at the pier. Captain Park walked up and spoke to him. Jian watched from a distance.", {
    "summary": "Doyun meets Captain Park at the pier, and Jian is wary of him", "author": "ai", "picked_by": "author",
    "characters_present": ["Doyun", "Jian", "Captain Park"],
    "new_entities": [{"type": "Character", "name": "Captain Park", "note": "An old man at the pier"},
                     {"type": "Item", "name": "old radio", "owner": "Doyun"},
                     {"type": "Location", "name": "pier"}],
    "events": [{"key": "a", "summary": "Doyun fixes the radio", "participants": ["Doyun"]}],
    "changes": [{"kind": "relation", "subject": "Jian", "object": "Doyun", "value": "wary", "trigger": "a"},
                {"kind": "move", "subject": "Doyun", "to": "pier"}],
})
EP2 = ("Captain Park handed out candy to the children. Jian heard a story about the Knight.", {
    "summary": "Captain Park appears again, and Jian hears about Doyun's past", "author": "ai",
    "characters_present": ["Jian", "Captain Park"],
    "events": [{"key": "a", "summary": "Captain Park tells the story of Doyun's past", "participants": ["Captain Park", "Jian"]}],
    "facets": [{"char": "Captain Park", "text": "Gentle around children", "type": "reveal"}],
})
EP3 = ("In the storm, Doyun pulled Jian out before looking for the cause of the breakdown. He left the radio with Jian.", {
    "summary": "Rescue in the storm. Doyun puts a person first for the first time", "author": "mixed",
    "characters_present": ["Doyun", "Jian"],
    "events": [{"key": "storm", "summary": "Rescue in the storm", "participants": ["Doyun", "Jian"]}],
    "changes": [{"kind": "relation", "subject": "Jian", "object": "Doyun", "value": "trust", "trigger": "storm"},
                {"kind": "item_move", "item": "old radio", "from": "Doyun", "to": "Jian", "trigger": "storm"}],
    "facets": [{"char": "Doyun", "text": "Starts putting people before causes", "type": "change", "trigger": "storm"}],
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

        wid = (await call("work", action="create", title="The Island Mechanic", genre="Modern fantasy", target_eps=50))["work_id"]
        await call("character", action="upsert", work_id=wid, name="Doyun", aliases=["the Knight"], tier="main",
                   personality={"core": "Quiet and meticulous", "speech": "Short, curt, polite"},
                   arc={"direction": "A man who only worked -> a man who stays by people"}, never=["Never apologizes first"])
        await call("character", action="upsert", work_id=wid, name="Jian", tier="main", personality={"core": "Blunt"})
        for ep, (text, ex) in enumerate((EP1, EP2, EP3), 1):
            ctx = await call("context_for", work_id=wid, ep=ep)
            if ep == 3:
                print(ctx.get("context", ""))
            await call("commit_episode", work_id=wid, ep=ep, text=text, extraction=ex)
        await call("context_for", work_id=wid, ep=5)  # episode 4 not recorded -> must be rejected
        await call("state", work_id=wid, kind="character", ep=3, name="Doyun")
        await call("state", work_id=wid, kind="relations", ep=1)
        await call("state", work_id=wid, kind="relations", ep=3)
        await call("state", work_id=wid, kind="items", ep=3)

    if not keep:
        from novel_mcp import graph
        with graph.driver().session() as sess:
            sess.run("MATCH (n {work_id:$w}) DETACH DELETE n", w=wid)


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
