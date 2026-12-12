"""Checks that text shown to the author contains no internal ids, English code values, or bracket symbols."""
import re

from pydantic import ValidationError

from novel_mcp import presenter
from novel_mcp.schema import Extraction

INTERNAL = [
    re.compile(r"\b(c|i|l)\d+\b"), re.compile(r"\be\d+_\d+\b"), re.compile(r"\bch\d+_\d+\b"),
    re.compile(r"\bf\d+_\d+\b"), re.compile(r"\bep\d+\b"), re.compile(r"\bw(?=[a-z0-9]*\d)[a-z0-9]{6}\b"),
    re.compile(r"\b[A-Z][A-Z_]{2,}\b"), re.compile(r"[{}\[\]]"),
    re.compile(r"\b[a-z]+_[a-z_]+\b"), re.compile(r"\b(exited|reveal|item_move|picked_by|characters_present|new_entities)\b"),
]


def clean(text: str):
    for p in INTERNAL:
        assert not p.search(text), f"내부값 노출: {p.pattern} in {text!r}"


FULL = {
    "ep": 3, "new_characters": [{"id": "c3", "name": "박 선장", "note": "노인"}],
    "merged": [{"type": "Character", "name": "도윤"}], "new_items": [{"id": "i1", "name": "칩"}],
    "new_locations": [{"id": "l1", "name": "선착장"}],
    "promoted": [{"name": "박 선장", "reappeared": True}, {"name": "해숙", "reappeared": False}],
    "relations": [{"a": "도윤", "b": "지안", "state": "동료"}],
    "item_moves": [{"item": "칩", "from": "도윤", "to": "강모"}, {"item": "칩", "from": None, "to": "도윤"}],
    "moves": [{"who": "도윤", "to": "선착장"}], "statuses": [{"who": "박 선장", "state": "dead"}],
    "roles": [{"who": "강모", "from": "extra", "to": "main"}],
    "facets": [{"who": "해숙", "type": "reveal", "text": "친절해짐"}, {"who": "도윤", "type": "change", "text": "챙김"}],
    "events": [{"id": "e3_1", "summary": "공개"}], "missing": [{"name": "강모", "seen_as": "강모"}],
    "portraits": [{"who": "도윤"}], "portrait_due": [{"name": "해숙", "n": 5}],
    "gone_appears": [{"name": "지안", "state": "exited"}],
    "rejected": [{"what": "relationship change", "name": "칠성", "reason": "unknown"},
                 {"what": "item handover", "name": "지안", "reason": "not_owner"},
                 {"what": "change cause", "name": "zz", "reason": "unknown_event"}],
}


def test_commit_summary_clean():
    clean(presenter.commit(FULL))
    clean(presenter.commit({"ep": 2, "already": True}))


def test_rejected_messages_clean():
    for code in presenter.REJECTED:
        clean(presenter.rejected(code, {"name": "도윤", "expected": 2, "got": 3, "missing": 2, "ep": 3}))
    clean(presenter.rejected("whatever", {}))


def test_validation_messages_clean():
    bad = [
        {"author": "robot"},
        {"summary": "", "author": "ai"},
        {"summary": "s", "author": "ai", "changes": [{"kind": "relation", "subject": "도윤"}]},
        {"summary": "s", "author": "ai", "changes": [{"kind": "status", "subject": "도윤", "value": "zombie"}]},
        {"summary": "s", "author": "ai", "facets": [{"char": "도윤", "text": "t", "type": "change"}]},
        {"summary": "s", "author": "ai", "events": [{"key": "a", "summary": "x"}, {"key": "a", "summary": "y"}]},
    ]
    for payload in bad:
        try:
            Extraction.model_validate(payload)
        except ValidationError as e:
            clean(presenter.validation(e))
        else:
            raise AssertionError(payload)


def test_context_overflow_never_drops_silently():
    long = "가" * 300
    chars = [{"name": f"인물{i}", "tier": t, "status": "active", "location": None, "note": long,
              "personality": {"core": long, "inner": long, "speech": "단답"}, "arc": {}, "never": [], "portrait": None,
              "facets": [{"ep": e, "type": "reveal", "text": long} for e in range(1, 6)]}
             for i, t in enumerate(["main", "main", "support", "support", "extra", "extra"])]
    d = {"work": {"title": "섬", "genre": "회귀", "target_eps": 100}, "ep": 9, "unknown": [],
         "recent": [{"no": n, "summary": long} for n in (6, 7, 8)],
         "relations": [{"a": "인물0", "b": "인물1", "state": "동료"}], "items": [{"owner": "인물0", "item": "칩"}],
         "characters": chars}
    text = presenter.context(d)
    assert len(text) <= presenter.CONTEXT_LIMIT
    assert "[Omitted]" in text and "state tool" in text


def test_state_texts_clean():
    c = {"name": "도윤", "tier": "main", "ep": 2, "status": "dead", "location": "선착장",
         "personality": {"core": "꼼꼼함", "speech": "단답"},
         "facets": [{"ep": 1, "type": "change", "text": "챙김", "cause": "구조 실패"}]}
    clean(presenter.character(c))
    clean(presenter.relations([{"a": "도윤", "b": "지안", "state": "동료", "since": 1}], 2))
    clean(presenter.items([{"item": "칩", "owner": None, "since": None}], 2))
    clean(presenter.work({"title": "섬", "genre": "회귀", "target_eps": 100, "last_ep": 0,
                          "characters": [{"name": "도윤", "tier": "main"}]}))
