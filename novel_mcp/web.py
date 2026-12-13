"""Web API for the co-writer agent. The screen (designed in Figma Make) only calls this API.
Writing and recording go through the agent (MCP tools); screen reads go to the graph engine directly. All sentences come from presenter."""
import asyncio
import datetime
import json
import os
import sys
import traceback
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import anthropic
from neo4j.exceptions import AuthError, ServiceUnavailable
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import graph, presenter
from .agent import AgentError, open_agent, spent
from .graph import Rejected

DAILY_LIMIT = int(os.environ.get("NOVEL_DAILY_LIMIT", "30"))  # shortcut: in-memory counter, resets on restart; tune after measuring real cost
BUDGET_USD = float(os.environ.get("NOVEL_BUDGET_USD", "20"))
_used = {"day": None, "n": 0}


def _spend():
    if spent() >= BUDGET_USD:
        raise AgentError("This demo has used up its writing budget. Thank you for trying it! The full app runs locally from the GitHub repository.")
    today = datetime.date.today()
    if _used["day"] != today:
        _used.update(day=today, n=0)
    if _used["n"] >= DAILY_LIMIT:
        raise AgentError("Today's demo generation limit has been reached. Please try again tomorrow.")
    _used["n"] += 1


def _error(e: Exception) -> tuple[int, str]:
    """Exception → (status code, sentence for the author)."""
    if isinstance(e, AgentError):
        return 400, str(e)
    if isinstance(e, Rejected):
        return 400, presenter.rejected(e.code, e.params)
    traceback.print_exception(e, file=sys.stderr)
    if isinstance(e, (ServiceUnavailable, AuthError)):
        return 503, presenter.DB_DOWN
    if isinstance(e, anthropic.APIError):
        return 502, "Could not reach the writing AI. Please try again in a moment."
    return 500, presenter.UNKNOWN_ERROR


class _Screen(StaticFiles):
    """The page itself is never cached: after a redeploy an old copy would point at script files that no longer exist (blank screen)."""

    def file_response(self, full_path, stat_result, scope, status_code=200):
        if str(full_path).endswith(".html"):
            return FileResponse(full_path, status_code=status_code, stat_result=stat_result, headers={"Cache-Control": "no-store"})
        return super().file_response(full_path, stat_result, scope, status_code)


def _writable(r):
    """The shared sample is read-only: visitors write in their own copy, so nobody's episodes leak into the next visitor's sample."""
    if r.path_params["w"] == os.environ.get("NOVEL_SAMPLE_WORK"):
        raise AgentError("The sample story can't be changed. Open the sample again to get your own copy to write in.")


def api(fn):
    async def handler(request):
        try:
            return JSONResponse(await fn(request))
        except Exception as e:
            code, summary = _error(e)
            return JSONResponse({"summary": summary}, status_code=code)

    return handler


def _sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


def stream_events(work):
    """Runs work(emit) and streams its progress as server-sent events. The last event is done or error."""
    async def gen():
        q: asyncio.Queue = asyncio.Queue()

        async def run():
            try:
                await q.put({"type": "done", **await work(q.put)})
            except Exception as e:
                await q.put({"type": "error", "summary": _error(e)[1]})

        task = asyncio.create_task(run())
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"  # keeps the connection open through quiet stretches such as recording
                    continue
                yield _sse(ev)
                if ev["type"] in ("done", "error"):
                    break
        finally:
            task.cancel()

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def create_app(llm=None) -> Starlette:
    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            app.state.agent = await open_agent(stack, llm)
            yield

    def agent(r):
        return r.app.state.agent

    async def create_work(r):
        b = await r.json()
        out = await agent(r).call("work", action="create", title=b.get("title", ""), genre=b.get("genre", ""),
                                  target_eps=int(b.get("target_eps") or 100), logline=b.get("logline", ""))
        return {"work_id": out["data"]["work_id"], "summary": out["summary"]}

    async def open_sample(r):
        """A fresh copy of the sample serial for this visitor; the server decides which work is the sample."""
        sample = os.environ.get("NOVEL_SAMPLE_WORK")
        if not sample:
            raise AgentError("There is no sample story on this server. Please start your own story.")
        return await run_in_threadpool(graph.copy_work, sample)

    async def setup_work(r):
        b = await r.json()
        _spend()
        return await agent(r).setup(b.get("text", ""))

    async def add_character(r):
        _writable(r)
        b = await r.json()
        out = await agent(r).call("character", action="upsert", work_id=r.path_params["w"], name=b.get("name", ""),
                                  tier=b.get("tier") or None, personality=b.get("personality") or None)
        return {"summary": out["summary"]}

    async def get_work(r):
        w = r.path_params["w"]
        d = await run_in_threadpool(graph.get_work, w)
        eps = await run_in_threadpool(graph.list_episodes, w)
        return {"title": d["title"], "last_ep": d["last_ep"], "target_eps": d["target_eps"], "episodes": eps}

    async def plan(r):
        _writable(r)
        _spend()
        return await agent(r).plan(r.path_params["w"])

    async def write_episode(r):
        b = await r.json()
        _writable(r)
        _spend()
        return await agent(r).write_episode(r.path_params["w"], int(b["ep"]), b.get("option_index"), b.get("custom"))

    async def write_episode_stream(r):
        """Same work, but streams the text as it is written. The screen uses this one."""
        try:
            b = await r.json()
            _writable(r)
            _spend()
        except Exception as e:
            code, summary = _error(e)
            return JSONResponse({"summary": summary}, status_code=code)
        a = agent(r)
        return stream_events(lambda emit: a.write_episode(r.path_params["w"], int(b["ep"]), b.get("option_index"),
                                                          b.get("custom"), emit=emit))

    async def get_episode(r):
        return await run_in_threadpool(graph.get_episode, r.path_params["w"], int(r.path_params["ep"]))

    async def get_graph(r):
        w = r.path_params["w"]
        ep = int(r.query_params.get("ep") or (await run_in_threadpool(graph.get_work, w))["last_ep"])
        g = await run_in_threadpool(graph.graph_at, w, ep)
        return {"nodes": [{"key": n["key"], "name": n["name"], "tier_label": presenter.tier_label(n["tier"]),
                           "status_label": "" if n["status"] == "active" else presenter.STATE[n["status"]]} for n in g["nodes"]],
                "edges": g["edges"]}

    async def get_character(r):
        w = r.path_params["w"]
        ep = int(r.query_params.get("ep") or (await run_in_threadpool(graph.get_work, w))["last_ep"])
        out = await agent(r).call("state", work_id=w, kind="character", ep=ep, name=r.path_params["name"])
        return {"summary": out["summary"]}

    async def review(r):
        _writable(r)
        b = await r.json()
        d = await run_in_threadpool(graph.review, r.path_params["w"], r.path_params["key"], bool(b.get("approve")))
        return {"summary": presenter.review(d)}

    async def keep_alive(r):
        # a daily write keeps a free Aura database from pausing after 3 idle days (called by the Vercel cron)
        await run_in_threadpool(graph.driver().execute_query, "MERGE (m:DemoSpend {id: 'demo'}) SET m.seen = timestamp()")
        return {"summary": "The story database is awake."}

    routes = [
        Route("/api/keep-alive", api(keep_alive), methods=["GET"]),
        Route("/api/works", api(create_work), methods=["POST"]),
        Route("/api/works/setup", api(setup_work), methods=["POST"]),
        Route("/api/works/sample", api(open_sample), methods=["POST"]),
        Route("/api/works/{w}", api(get_work), methods=["GET"]),
        Route("/api/works/{w}/characters", api(add_character), methods=["POST"]),
        Route("/api/works/{w}/characters/{name}", api(get_character), methods=["GET"]),
        Route("/api/works/{w}/plan", api(plan), methods=["POST"]),
        Route("/api/works/{w}/episodes", api(write_episode), methods=["POST"]),
        Route("/api/works/{w}/episodes/stream", write_episode_stream, methods=["POST"]),
        Route("/api/works/{w}/episodes/{ep:int}", api(get_episode), methods=["GET"]),
        Route("/api/works/{w}/graph", api(get_graph), methods=["GET"]),
        Route("/api/works/{w}/pending/{key}", api(review), methods=["POST"]),
    ]
    root = Path(__file__).resolve().parent.parent
    dist = next((d for d in (root / "design" / "dist", root / "public") if d.is_dir()), None)  # public/ is the Vercel build output
    if dist:  # serve the built screen from the same address
        routes.append(Mount("/", _Screen(directory=dist, html=True)))
    origins = os.environ.get("NOVEL_CORS", "*").split(",")
    return Starlette(routes=routes, lifespan=lifespan,
                     middleware=[Middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])])


def main():
    import uvicorn

    uvicorn.run(create_app(), host=os.environ.get("NOVEL_HOST", "127.0.0.1"), port=int(os.environ.get("NOVEL_PORT", "8787")))


if __name__ == "__main__":
    main()
