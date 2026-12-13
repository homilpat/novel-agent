"""Full flow: web API -> agent -> MCP server -> graph. Uses a fake in place of Claude, so it runs at no cost."""
import pytest
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.testclient import TestClient

from novel_mcp.agent import XJudge, XChange, XChar, XEvent, XNew, XOut, XSetup, to_extraction
from novel_mcp.schema import Extraction
from novel_mcp.web import create_app
from test_presenter import clean


class FakeLLM:
    async def setup(self, text):
        assert "한서윤" in text
        c = dict(inner="", arc_direction="", never=[])
        return XSetup(title="달이 잠든 궁전", genre="로맨스 판타지", target_eps=100, logline="서기관이 운명을 바꾼다.", characters=[
            XChar(name="한서윤", tier="main", by_author=True, core="냉철하지만 약자에게 다정함", speech="차분한 존댓말", **c),
            XChar(name="강도겸", tier="main", by_author=True, core="능청스러움", speech="느긋한 반말", **c),
            XChar(name="윤 상궁", tier="support", by_author=False, core="왕실 비밀을 아는 노인", speech="낮은 하오체", **c)])

    async def plan(self, context, n):
        assert "[Story]" in context
        return [{"axis_label": "관계", "title": f"선택 {i}", "summary": "도윤이 박 선장을 만난다.", "new_elements": ["박 선장"]} for i in range(n)]

    async def write(self, context, direction, on_text=None):
        text = "도윤은 선착장에서 박 선장을 만났다.\n\n지안이 뒤따라왔다."
        if on_text:
            for i in range(0, len(text), 5):
                await on_text(text[i:i + 5])
        return text

    async def judge(self, text):
        # a made-up quote must be dropped; the weak ending is a hard issue on its own
        return XJudge(ai_phrases=["not in the text"], telling=[], weak_ending=True, ending_note="It resolves everything.")

    async def revise(self, context, text, problems, on_text=None):
        assert problems and "[Story]" in context
        self.revised = True
        if on_text:
            await on_text(text)
        return text

    async def extract(self, context, text, names, portrait_due):
        assert "도윤" in names
        return XOut(
            summary="도윤이 박 선장을 만난다", characters_present=["도윤", "지안", "박 선장"], characters_mentioned=[],
            new_entities=[XNew(type="Character", name="박 선장", note="선착장 노인", owner="")],
            events=[XEvent(key="a", summary="만남", type="만남", participants=["도윤"], causes=[])],
            changes=[XChange(kind="relation", subject="도윤", object="지안", item="", to="", from_owner="", value="경계", trigger="a")],
            facets=[], portraits=[],
        )


def test_to_extraction_drops_empty_and_renames_from():
    x = XOut(summary="s", characters_present=[], characters_mentioned=[], new_entities=[], events=[], facets=[], portraits=[],
             changes=[XChange(kind="item_move", subject="", object="", item="칩", to="지안", from_owner="도윤", value="", trigger="")])
    d = to_extraction(x, "ai", "author")
    assert d["changes"] == [{"kind": "item_move", "item": "칩", "to": "지안", "from": "도윤"}]
    Extraction.model_validate(d)


@pytest.fixture
def client(db):
    with TestClient(create_app(FakeLLM())) as c:
        yield c


def test_full_flow(db, client):
    r = client.post("/api/works", json={"title": "섬의 수리공", "genre": "현대 판타지", "target_eps": 50})
    w = r.json()["work_id"]
    try:
        clean(r.json()["summary"])
        for name in ("도윤", "지안"):
            r = client.post(f"/api/works/{w}/characters", json={"name": name, "tier": "main", "personality": {"core": "무뚝뚝함"}})
            assert r.status_code == 200
            clean(r.json()["summary"])

        r = client.post(f"/api/works/{w}/plan")
        plan = r.json()
        assert plan["ep"] == 1 and len(plan["options"]) == 5

        r = client.post(f"/api/works/{w}/episodes", json={"ep": 1, "option_index": 0})
        assert r.status_code == 200, r.json()
        out = r.json()
        for text in [out["summary"], *out["checks"], *[p["label"] for p in out["pending"]]]:
            clean(text)
        assert any("박 선장" in p["label"] for p in out["pending"])

        g = client.get(f"/api/works/{w}/graph?ep=1").json()
        assert {n["name"]: n["tier_label"] for n in g["nodes"]}["박 선장"] == "Minor"
        assert [e["label"] for e in g["edges"]] == ["경계"]

        key = next(p["key"] for p in out["pending"] if "박 선장" in p["label"])
        r = client.post(f"/api/works/{w}/pending/{key}", json={"approve": False})
        clean(r.json()["summary"])
        assert "박 선장" not in [n["name"] for n in client.get(f"/api/works/{w}/graph?ep=1").json()["nodes"]]

        clean(client.get(f"/api/works/{w}/characters/도윤?ep=1").json()["summary"])
        assert client.get(f"/api/works/{w}").json()["episodes"] == [{"ep": 1, "summary": "도윤이 박 선장을 만난다"}]
        assert "선착장" in client.get(f"/api/works/{w}/episodes/1").json()["text"]
    finally:
        with db.driver().session() as s:
            s.run("MATCH (n {work_id:$w}) DETACH DELETE n", w=w)


def test_errors_are_sentences(db, client):
    for r in (client.post("/api/works/wnone00/plan"),
              client.post("/api/works/wnone00/episodes", json={"ep": 1, "option_index": 0}),
              client.get("/api/works/wnone00/episodes/3")):
        assert r.status_code == 400
        clean(r.json()["summary"])


def test_missing_api_key_is_a_sentence(db, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    with TestClient(create_app()) as c:
        w = c.post("/api/works", json={"title": "키 없음"}).json()["work_id"]
        try:
            r = c.post(f"/api/works/{w}/plan")
            assert r.status_code == 400 and ".env" in r.json()["summary"]
        finally:
            with db.driver().session() as s:
                s.run("MATCH (n {work_id:$w}) DETACH DELETE n", w=w)


def test_setup_from_natural_language(db, client):
    text = "달이 잠든 궁전. 로판 100화. 죽음을 되돌린 서기관 한서윤이 왕실 비밀을 밝힌다. 강도겸은 능청스러운 조력자."
    r = client.post("/api/works/setup", json={"text": text})
    assert r.status_code == 200, r.json()
    out = r.json()
    w = out["work_id"]
    try:
        clean(out["summary"])
        assert [p["label"] for p in out["pending"]] == ["Added by AI: 윤 상궁 (Supporting) - 왕실 비밀을 아는 노인"]
        names = {n["name"]: n["tier_label"] for n in client.get(f"/api/works/{w}/graph?ep=0").json()["nodes"]}
        assert names == {"한서윤": "Lead", "강도겸": "Lead", "윤 상궁": "Supporting"}
        assert db.get_character(w, "한서윤")["personality"]["speech"] == "차분한 존댓말"
        assert client.post("/api/works/setup", json={"text": " "}).status_code == 400
    finally:
        with db.driver().session() as s:
            s.run("MATCH (n {work_id:$w}) DETACH DELETE n", w=w)


def _events(body: str) -> list[dict]:
    import json
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


def test_episode_streams_text_then_result(db, client):
    w = client.post("/api/works", json={"title": "흐름"}).json()["work_id"]
    try:
        client.post(f"/api/works/{w}/characters", json={"name": "도윤", "tier": "main"})
        client.post(f"/api/works/{w}/characters", json={"name": "지안", "tier": "main"})
        client.post(f"/api/works/{w}/plan")
        evs = _events(client.post(f"/api/works/{w}/episodes/stream", json={"ep": 1, "option_index": 1}).text)
        assert [e["phase"] for e in evs if e["type"] == "phase"] == ["writing", "checking", "revising", "recording"]  # the short fake text triggers one revision
        done = evs[-1]
        assert done["type"] == "done" and "".join(e["delta"] for e in evs[evs.index({"type": "phase", "phase": "revising"}):] if e["type"] == "text") == done["text"]
        clean(done["summary"])
        err = _events(client.post(f"/api/works/{w}/episodes/stream", json={"ep": 2, "option_index": 0}).text)
        assert err[-1]["type"] == "error"
        clean(err[-1]["summary"])
    finally:
        with db.driver().session() as s:
            s.run("MATCH (n {work_id:$w}) DETACH DELETE n", w=w)


def test_budget_adds_up_and_stops_with_a_sentence(db, monkeypatch):
    from types import SimpleNamespace
    from novel_mcp import agent, web
    before = agent.spent()
    use = SimpleNamespace(input_tokens=1000, output_tokens=100, cache_creation_input_tokens=None, cache_read_input_tokens=None)
    try:
        agent._record(use)
        agent._record(use)
        assert agent.spent() - before == pytest.approx(0.012)  # 2 x ($0.004 in + $0.002 out)
        monkeypatch.setattr(web, "BUDGET_USD", 0.0)
        with pytest.raises(agent.AgentError) as e:
            web._spend()
        clean(str(e.value))
    finally:  # give the test spend back so the real demo budget is untouched
        db.driver().execute_query("MATCH (m:DemoSpend {id: 'demo'}) SET m.usd = m.usd - 0.012")


def test_keep_alive_touches_the_database(db, client):
    r = client.get("/api/keep-alive")
    assert r.status_code == 200
    clean(r.json()["summary"])
    from novel_mcp import agent
    assert isinstance(agent.spent(), float)  # the record keep-alive creates must still read as a number


def test_sample_gives_each_visitor_a_copy(db, client, work, monkeypatch):
    db.driver().execute_query("CREATE (:Character {work_id:$w, id:'c1', name:'가'})-[:RELATES {state:'믿음'}]->(:Character {work_id:$w, id:'c2', name:'나'})", w=work)
    monkeypatch.setenv("NOVEL_SAMPLE_WORK", work)
    r = client.post("/api/works/sample")
    assert r.status_code == 200
    copy = r.json()["work_id"]
    try:
        assert copy != work and r.json()["title"] == "테스트 작품"
        count = lambda w: db.driver().execute_query("MATCH (n {work_id:$w}) RETURN count(n) AS n", w=w).records[0]["n"]
        assert count(copy) == count(work) == 3
        rel = db.driver().execute_query("MATCH (:Character {work_id:$w, id:'c1'})-[r:RELATES]->(:Character {work_id:$w, id:'c2'}) RETURN r.state AS s", w=copy).records
        assert [x["s"] for x in rel] == ["믿음"]
    finally:
        db.driver().execute_query("MATCH (n {work_id:$w}) DETACH DELETE n", w=copy)
    for path in ("plan", "episodes", "episodes/stream", "characters", "pending/x"):  # the original stays read-only
        r = client.post(f"/api/works/{work}/{path}", json={"ep": 1, "name": "다", "approve": True})
        assert r.status_code == 400, path
        clean(r.json()["summary"])
    assert count(work) == 3
    monkeypatch.delenv("NOVEL_SAMPLE_WORK")
    r = client.post("/api/works/sample")
    assert r.status_code == 400
    clean(r.json()["summary"])


def test_page_is_never_cached(tmp_path, monkeypatch):
    from novel_mcp import web
    (tmp_path / "index.html").write_text("<p>hi</p>")
    (tmp_path / "app.js").write_text("1")
    app = Starlette(routes=[Mount("/", web._Screen(directory=tmp_path, html=True))])
    with TestClient(app) as c:
        assert c.get("/").headers["cache-control"] == "no-store"
        assert c.get("/", headers={"if-none-match": c.get("/").headers.get("etag", "x")}).status_code == 200
        assert "no-store" not in c.get("/app.js").headers.get("cache-control", "")
