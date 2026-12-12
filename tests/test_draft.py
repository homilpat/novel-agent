"""Draft checks: code measures (no database or AI) and turning the AI editor's verdict into issues."""
from novel_mcp import draft, presenter
from tests.test_presenter import clean

GOOD = "\n\n".join(
    f"Mira stepped onto pier {i}. The rope was wet under her palm.\n\n\"Late again,\" Doyun said from the dark."
    for i in range(110))
GOOD += "\n\nThen the radio crackled, and a dead man's voice said her name."


def codes(issues):
    return {i["code"] for i in issues}


def test_good_draft_has_no_hard_issue():
    issues = draft.check(GOOD)
    assert not [i for i in issues if i["hard"]], issues


def test_length_is_hard_and_departed_is_soft():
    assert "too_short" in codes(draft.check("Short."))
    assert "too_long" in codes(draft.check(GOOD + (" word" * 2000)))
    issues = draft.check(GOOD + " Captain Park waved.", [{"name": "Captain Park", "state": "dead", "aliases": []}])
    assert [i["hard"] for i in issues if i["code"] == "departed_appears"] == [False]


def test_departed_matches_whole_names_and_aliases():
    dead = [{"name": "Ann", "state": "dead", "aliases": ["the Knight"]}]
    assert "departed_appears" not in codes(draft.check("Anne smiled.", dead))
    assert "departed_appears" in codes(draft.check("The Knight smiled.", dead))
    assert "departed_appears" in codes(draft.check("박 선장이 웃었다.", [{"name": "박 선장", "state": "exited", "aliases": []}]))


def test_judged_drops_made_up_quotes():
    text = "It was a testament to her will. A flicker of hope. The weight of it all. She was sad."
    issues = draft.judged(["a testament to", "A flicker of", "The weight of", "never written"], ["She was sad", "made up"],
                          True, "It resolves everything.", text)
    by = {i["code"]: i for i in issues}
    assert by["ai_phrases"]["hard"] and "never written" not in by["ai_phrases"]["phrases"]
    assert by["telling"]["examples"] == ["She was sad"] and not by["telling"]["hard"]
    assert by["no_hook"]["hard"]
    few = draft.judged(["a testament to"], [], False, "", text)
    assert codes(few) == {"ai_phrase_few"} and not few[0]["hard"]


def test_issue_sentences_are_clean():
    text = "She was sad. A testament to it.\n\nAnd so, all was well."
    issues = draft.check(text, [{"name": "Ann", "state": "dead", "aliases": []}]) + \
        draft.judged(["A testament to"], ["She was sad"], True, "", text) + [
        {"code": "repetition", "phrases": ["the rope was wet under"]},
        {"code": "long_sentences", "n": 2, "example": "x"}, {"code": "long_paragraphs", "n": 1, "example": "y"},
        {"code": "too_long", "words": 4000, "target": draft.WORDS}]
    for s in [presenter.draft(issues), presenter.draft([]), *map(presenter.draft_issue, issues)]:
        clean(s)


def test_names_are_not_repetition_and_long_paragraphs_count_words():
    text = "\n\n".join("She walked into the Hall of Lasting Spring again." for _ in range(4))
    assert "repetition" not in codes(draft.check(text))
    assert "repetition" in codes(draft.check("\n\n".join("she could not stop the shaking again" for _ in range(4))))
    beats = "\"No.\" She stood. \"Not now.\" He sighed. \"Fine.\" The door shut."
    assert "long_paragraphs" not in codes(draft.check(beats))
    assert "long_paragraphs" in codes(draft.check(" ".join(["word"] * 95) + "."))
