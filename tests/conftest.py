import pytest

from novel_mcp import graph


@pytest.fixture
def db():
    try:
        graph.driver().verify_connectivity()
    except Exception:
        pytest.skip("Neo4j에 연결할 수 없음")
    return graph


@pytest.fixture
def work(db):
    w = db.create_work("테스트 작품", "회귀", 100, "")["work_id"]
    yield w
    with db.driver().session() as s:
        s.run("MATCH (n {work_id:$w}) DETACH DELETE n", w=w)
