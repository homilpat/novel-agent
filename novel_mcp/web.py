"""공동작가 에이전트의 웹 API. 화면(Figma Make)은 이 API만 부른다.
쓰기와 집필은 에이전트(MCP 도구)로, 화면용 읽기는 그래프 엔진에서 바로 한다. 응답의 문장은 모두 presenter가 만든다."""
import datetime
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
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import graph, presenter
from .agent import AgentError, open_agent
from .graph import Rejected

DAILY_LIMIT = int(os.environ.get("NOVEL_DAILY_LIMIT", "30"))  # shortcut: 메모리 카운터라 재시작하면 초기화, 공개 전 실측 비용으로 조정
_used = {"day": None, "n": 0}


def _spend():
    today = datetime.date.today()
    if _used["day"] != today:
        _used.update(day=today, n=0)
    if _used["n"] >= DAILY_LIMIT:
        raise AgentError("오늘 시연용 생성 횟수를 다 썼어요. 내일 다시 시도해 주세요.")
    _used["n"] += 1


def api(fn):
    async def handler(request):
        try:
            return JSONResponse(await fn(request))
        except AgentError as e:
            return JSONResponse({"summary": str(e)}, status_code=400)
        except Rejected as e:
            return JSONResponse({"summary": presenter.rejected(e.code, e.params)}, status_code=400)
        except (ServiceUnavailable, AuthError):
            traceback.print_exc(file=sys.stderr)
            return JSONResponse({"summary": presenter.DB_DOWN}, status_code=503)
        except anthropic.APIError:
            traceback.print_exc(file=sys.stderr)
            return JSONResponse({"summary": "글쓰기 AI에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요."}, status_code=502)
        except Exception:
            traceback.print_exc(file=sys.stderr)
            return JSONResponse({"summary": presenter.UNKNOWN_ERROR}, status_code=500)

    return handler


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

    async def setup_work(r):
        b = await r.json()
        _spend()
        return await agent(r).setup(b.get("text", ""))

    async def add_character(r):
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
        _spend()
        return await agent(r).plan(r.path_params["w"])

    async def write_episode(r):
        b = await r.json()
        _spend()
        return await agent(r).write_episode(r.path_params["w"], int(b["ep"]), b.get("option_index"), b.get("custom"))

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
        b = await r.json()
        d = await run_in_threadpool(graph.review, r.path_params["w"], r.path_params["key"], bool(b.get("approve")))
        return {"summary": presenter.review(d)}

    routes = [
        Route("/api/works", api(create_work), methods=["POST"]),
        Route("/api/works/setup", api(setup_work), methods=["POST"]),
        Route("/api/works/{w}", api(get_work), methods=["GET"]),
        Route("/api/works/{w}/characters", api(add_character), methods=["POST"]),
        Route("/api/works/{w}/characters/{name}", api(get_character), methods=["GET"]),
        Route("/api/works/{w}/plan", api(plan), methods=["POST"]),
        Route("/api/works/{w}/episodes", api(write_episode), methods=["POST"]),
        Route("/api/works/{w}/episodes/{ep:int}", api(get_episode), methods=["GET"]),
        Route("/api/works/{w}/graph", api(get_graph), methods=["GET"]),
        Route("/api/works/{w}/pending/{key}", api(review), methods=["POST"]),
    ]
    dist = Path(__file__).resolve().parent.parent / "design" / "dist"
    if dist.is_dir():  # 빌드한 화면을 같은 주소에서 내보낸다
        routes.append(Mount("/", StaticFiles(directory=dist, html=True)))
    origins = os.environ.get("NOVEL_CORS", "*").split(",")
    return Starlette(routes=routes, lifespan=lifespan,
                     middleware=[Middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])])


def main():
    import uvicorn

    uvicorn.run(create_app(), host=os.environ.get("NOVEL_HOST", "127.0.0.1"), port=int(os.environ.get("NOVEL_PORT", "8787")))


if __name__ == "__main__":
    main()
