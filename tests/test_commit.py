import pytest
from pydantic import ValidationError

from novel_mcp.graph import Rejected
from novel_mcp.schema import Extraction


def ex(**kw):
    base = {"summary": "요약", "author": "ai", "characters_present": []}
    return Extraction.model_validate(base | kw)


def setup_cast(db, w):
    db.upsert_character(w, "도윤", {"tier": "main"}, ["한 기사"], "author")
    db.upsert_character(w, "지안", {"tier": "main"}, [], "author")


def test_new_extra_and_promotion_on_reappear(db, work):
    setup_cast(db, work)
    out = db.commit_episode(work, 1, "도윤과 박 선장", ex(
        characters_present=["도윤", "박 선장"],
        new_entities=[{"type": "Character", "name": "박 선장", "note": "노인"}]))
    assert [c["name"] for c in out["new_characters"]] == ["박 선장"]
    assert out["promoted"] == []
    out = db.commit_episode(work, 2, "박 선장", ex(characters_present=["박 선장"]))
    assert out["promoted"] == [{"name": "박 선장", "reappeared": True}]


def test_relation_change_closes_old_edge(db, work):
    setup_cast(db, work)
    e = [{"key": "a", "summary": "만남"}]
    db.commit_episode(work, 1, "", ex(events=e, changes=[{"kind": "relation", "subject": "도윤", "object": "지안", "value": "경계"}]))
    db.commit_episode(work, 2, "", ex(events=e, changes=[{"kind": "relation", "subject": "도윤", "object": "지안", "value": "동료", "trigger": "a"}]))
    assert [r["state"] for r in db.relations_at(work, 1)] == ["경계"]
    assert [r["state"] for r in db.relations_at(work, 2)] == ["동료"]


def test_item_move_from_non_owner_rejected(db, work):
    setup_cast(db, work)
    out = db.commit_episode(work, 1, "", ex(
        new_entities=[{"type": "Item", "name": "칩", "owner": "도윤"}],
        changes=[{"kind": "item_move", "item": "칩", "from": "지안", "to": "도윤"}]))
    assert out["rejected"][0]["reason"] == "not_owner"
    assert db.items_at(work, 1)[0]["owner"] == "도윤"


def test_resend_same_episode_is_noop(db, work):
    setup_cast(db, work)
    payload = ex(changes=[{"kind": "relation", "subject": "도윤", "object": "지안", "value": "동료"}])
    db.commit_episode(work, 1, "", payload)
    assert db.commit_episode(work, 1, "", payload) == {"already": True, "ep": 1}
    with db.driver().session() as s:
        assert s.run("MATCH (c:Change {work_id:$w, ep:1}) RETURN count(c) AS n", w=work).single()["n"] == 1


def test_episode_gap_rejected(db, work):
    with pytest.raises(Rejected) as e:
        db.commit_episode(work, 2, "", ex())
    assert e.value.code == "ep_gap"


def test_unknown_name_rejects_only_that_item(db, work):
    setup_cast(db, work)
    out = db.commit_episode(work, 1, "", ex(changes=[
        {"kind": "relation", "subject": "도윤", "object": "칠성", "value": "적"},
        {"kind": "relation", "subject": "도윤", "object": "지안", "value": "동료"}]))
    assert [r["name"] for r in out["rejected"]] == ["칠성"]
    assert len(db.relations_at(work, 1)) == 1


def test_change_facet_needs_trigger():
    with pytest.raises(ValidationError):
        ex(facets=[{"char": "도윤", "text": "달라짐", "type": "change"}])


def test_missing_alert_and_alias(db, work):
    setup_cast(db, work)
    out = db.commit_episode(work, 1, "한 기사는 지안을 보았다.", ex(characters_present=["지안"]))
    assert out["missing"] == [{"name": "도윤", "seen_as": "한 기사"}]


def test_dead_character_appearing_is_flagged(db, work):
    setup_cast(db, work)
    db.commit_episode(work, 1, "", ex(changes=[{"kind": "status", "subject": "지안", "value": "dead"}]))
    out = db.commit_episode(work, 2, "지안이 웃었다.", ex(characters_present=["지안"]))
    assert out["gone_appears"] == [{"name": "지안", "state": "dead"}]


def test_context_blocked_until_previous_committed(db, work):
    setup_cast(db, work)
    db.context_data(work, 1, None)
    with pytest.raises(Rejected) as e:
        db.context_data(work, 2, None)
    assert e.value.code == "prev_missing"


def test_facets_timeline_and_location(db, work):
    setup_cast(db, work)
    db.commit_episode(work, 1, "", ex(
        new_entities=[{"type": "Location", "name": "선착장"}],
        events=[{"key": "a", "summary": "구조 실패"}],
        changes=[{"kind": "move", "subject": "도윤", "to": "선착장"}],
        facets=[{"char": "도윤", "text": "사람을 먼저 챙김", "type": "change", "trigger": "a"}]))
    c = db.get_character(work, "도윤", 1)
    assert c["location"] == "선착장"
    assert c["facets"] == [{"ep": 1, "type": "change", "text": "사람을 먼저 챙김", "cause": "구조 실패"}]


def test_portrait_absorbs_older_facets_in_context(db, work):
    setup_cast(db, work)
    e = [{"key": "a", "summary": "사건"}]
    db.commit_episode(work, 1, "", ex(events=e, facets=[{"char": "도윤", "text": "옛 면", "type": "reveal"}]))
    db.commit_episode(work, 2, "", ex(portraits=[{"char": "도윤", "text": "정리된 인물상"}]))
    db.commit_episode(work, 3, "", ex(events=e, facets=[{"char": "도윤", "text": "새 면", "type": "change", "trigger": "a"}]))
    doyun = next(c for c in db.context_data(work, 4, ["도윤"])["characters"])
    assert doyun["portrait"]["text"] == "정리된 인물상"
    assert [f["text"] for f in doyun["facets"]] == ["새 면"]
    # the graph still keeps the old facet
    assert [f["text"] for f in db.get_character(work, "도윤", 3)["facets"]] == ["옛 면", "새 면"]


def test_portrait_due_after_many_facets(db, work):
    setup_cast(db, work)
    facets = [{"char": "도윤", "text": f"면 {i}", "type": "reveal"} for i in range(5)]
    out = db.commit_episode(work, 1, "", ex(characters_present=["도윤"], facets=facets))
    assert out["portrait_due"] == [{"name": "도윤", "n": 5}]


def test_rebuild_matches_incremental(db, work):
    setup_cast(db, work)
    db.commit_episode(work, 1, "", ex(
        new_entities=[{"type": "Item", "name": "칩", "owner": "도윤"}],
        changes=[{"kind": "relation", "subject": "도윤", "object": "지안", "value": "경계"}]))
    db.commit_episode(work, 2, "", ex(changes=[
        {"kind": "relation", "subject": "도윤", "object": "지안", "value": "동료"},
        {"kind": "item_move", "item": "칩", "to": "지안"}]))
    before = [db.relations_at(work, e) for e in (1, 2)] + [db.items_at(work, e) for e in (1, 2)]
    db.rebuild(work)
    after = [db.relations_at(work, e) for e in (1, 2)] + [db.items_at(work, e) for e in (1, 2)]
    assert before == after


def test_role_changes_over_time(db, work):
    setup_cast(db, work)
    db.commit_episode(work, 1, "", ex(new_entities=[{"type": "Character", "name": "조언겸"}], characters_present=["조언겸"]))
    db.commit_episode(work, 2, "", ex(characters_present=["조언겸"]))  # reappears -> support
    out = db.commit_episode(work, 3, "", ex(changes=[{"kind": "role", "subject": "조언겸", "value": "main"},
                                                      {"kind": "role", "subject": "지안", "value": "support"}]))
    assert out["roles"] == [{"who": "조언겸", "from": "support", "to": "main"}, {"who": "지안", "from": "main", "to": "support"}]
    assert [db.get_character(work, "조언겸", n)["tier"] for n in (1, 2, 3)] == ["extra", "support", "main"]
    assert db.get_character(work, "지안", 2)["tier"] == "main"
    tiers = {n["name"]: n["tier"] for n in db.graph_at(work, 1)["nodes"]}
    assert tiers["조언겸"] == "extra" and tiers["지안"] == "main"
    db.upsert_character(work, "지안", {"tier": "main"}, [], "author")  # author reverts it
    assert db.get_character(work, "지안", 3)["tier"] == "main"
    before = db.get_character(work, "조언겸", 2)["tier"]
    db.rebuild(work)
    assert db.get_character(work, "조언겸", 2)["tier"] == before
    assert db.get_character(work, "지안", 3)["tier"] == "main"


def test_dead_main_leaves_default_context(db, work):
    setup_cast(db, work)
    db.commit_episode(work, 1, "", ex(changes=[{"kind": "status", "subject": "지안", "value": "dead"}]))
    names = [c["name"] for c in db.context_data(work, 2, None)["characters"]]
    assert "도윤" in names and "지안" not in names
    assert db.graph_at(work, 1)["nodes"][1]["status"] == "dead"


def test_item_move_to_current_owner_is_ignored(db, work):
    setup_cast(db, work)
    out = db.commit_episode(work, 1, "", ex(
        new_entities=[{"type": "Item", "name": "탁본", "owner": "도윤"}],
        changes=[{"kind": "item_move", "item": "탁본", "to": "도윤"}]))
    assert out["item_moves"] == [{"item": "탁본", "from": None, "to": "도윤"}]


def test_mentioned_characters_raise_no_alerts(db, work):
    # talked about or remembered, not on stage: no missing-cast alert, and a dead one is not "back"
    setup_cast(db, work)
    db.commit_episode(work, 1, "", ex(changes=[{"kind": "status", "subject": "지안", "value": "dead"}]))
    out = db.commit_episode(work, 2, "도윤은 지안을 떠올렸다.", ex(characters_present=["도윤"], characters_mentioned=["지안"]))
    assert out["missing"] == [] and out["gone_appears"] == []
    out = db.commit_episode(work, 3, "지안이 문을 열었다.", ex(characters_present=["지안"], characters_mentioned=["지안"]))
    assert out["gone_appears"] == [{"name": "지안", "state": "dead"}]
