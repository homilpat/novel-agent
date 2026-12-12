"""Draft checks: pure text rules, no database or AI."""
from novel_mcp import draft, presenter
from tests.test_presenter import clean

GOOD = "\n\n".join(
    f"Mira stepped onto pier {i}. The rope was wet under her palm.\n\n\"Late again,\" Doyun said from the dark."
    for i in range(110))
GOOD += "\n\nThen the radio crackled, and a dead man's voice said her name."


def codes(text, departed=None):
    return {i["code"] for i in draft.check(text, departed)}


def test_good_draft_has_no_hard_issue():
    issues = draft.check(GOOD)
    assert not [i for i in issues if i["hard"]], issues


def test_length_and_hook_and_ai_phrases():
    short = "She felt so sad. It was a testament to her tapestry of grief. She couldn't help but delve.\n\nAnd so, all was well."
    c = codes(short)
    assert {"too_short", "telling", "ai_phrases", "no_hook"} <= c
    assert "too_long" in codes(GOOD + (" word" * 2000))


def test_departed_matches_whole_names_and_aliases():
    dead = [{"name": "Ann", "state": "dead", "aliases": ["the Knight"]}]
    assert "departed_appears" not in codes("Anne smiled.", dead)
    assert "departed_appears" in codes("The Knight smiled.", dead)
    assert "departed_appears" in codes("박 선장이 웃었다.", [{"name": "박 선장", "state": "exited", "aliases": []}])


def test_issue_sentences_are_clean():
    text = "She felt so sad. " * 3 + "A testament to the tapestry. Delve.\n\nAnd so, all was well."
    issues = draft.check(text, [{"name": "Ann", "state": "dead", "aliases": []}]) + [
        {"code": "repetition", "phrases": ["the rope was wet under"]},
        {"code": "long_sentences", "n": 2, "example": "x"}, {"code": "long_paragraphs", "n": 1, "example": "y"},
        {"code": "too_long", "words": 4000, "target": draft.WORDS}]
    for s in [presenter.draft(issues), presenter.draft([])]:
        clean(s)
