"""Draft checks. check() covers what code measures better than AI (length, sentence and paragraph length, repetition,
departed characters named). judged() turns an AI editor's verdict (AI-sounding phrases, named emotions, a weak ending)
into the same issue form. Returns internal issue codes; presenter turns them into sentences.
Hard issues trigger one automatic revision in the agent; soft ones are only shown to the author."""
import re
from collections import Counter

# shortcut: these thresholds are judgment calls for English web serials, not measured; tune them with real episodes.
WORDS = (2000, 2500)          # target length
WORDS_OK = (1800, 3000)       # outside this range is a hard issue
LONG_SENTENCE = 35            # words
LONG_PARAGRAPH = 90           # words, about six lines on a phone
AI_PHRASES_HARD = 3           # this many AI-sounding phrases make it a hard issue
HARD = {"too_short", "too_long", "no_hook", "ai_phrases"}


def mentions(name: str, text: str) -> bool:
    # shortcut: Latin-letter names match as whole words, ignoring case ("Ann" is not in "Anne", "the Knight" matches
    # "The Knight"); other scripts, such as Korean names with attached particles, match as substrings.
    # Upgrade to proper tokenization if misses show up.
    if name.isascii():
        return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I) is not None
    return name in text


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?…])[\"”’']?\s+", text) if s.strip()]


def _mark(issues: list[dict]) -> list[dict]:
    for i in issues:
        i["hard"] = i["code"] in HARD
    return issues


def check(text: str, departed: list[dict] | None = None) -> list[dict]:
    """departed: [{"name", "state", "aliases"}] for characters dead or out of the story before this episode."""
    issues = []
    words = len(text.split())
    if words < WORDS_OK[0]:
        issues.append({"code": "too_short", "words": words, "target": WORDS})
    elif words > WORDS_OK[1]:
        issues.append({"code": "too_long", "words": words, "target": WORDS})

    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    long_s = [s for p in paragraphs for s in _sentences(p) if len(s.split()) > LONG_SENTENCE]
    if long_s:
        issues.append({"code": "long_sentences", "n": len(long_s), "example": long_s[0][:120]})
    long_p = [p for p in paragraphs if len(p.split()) > LONG_PARAGRAPH]
    if long_p:
        issues.append({"code": "long_paragraphs", "n": len(long_p), "example": long_p[0][:120]})

    tokens = re.findall(r"[A-Za-z']+", text)
    # shortcut: a word that is never written in lowercase is taken as part of a name or place, which repeats
    # naturally; phrases containing one are skipped. Misses names that are also common words ("Spring").
    lower = {t for t in tokens if t.islower()}
    names = {t for t in tokens if t[0].isupper() and t.lower() not in lower}
    grams = Counter(" ".join(tokens[i:i + 5]).lower() for i in range(len(tokens) - 4)
                    if not names.intersection(tokens[i:i + 5]))
    repeated = [g for g, n in grams.most_common(5) if n >= 3]
    if repeated:
        issues.append({"code": "repetition", "phrases": repeated[:3]})

    for d in departed or []:
        if any(len(n) >= 2 and mentions(n, text) for n in [d["name"], *d.get("aliases", [])]):
            issues.append({"code": "departed_appears", "name": d["name"], "state": d["state"]})
    return _mark(issues)


def judged(ai_phrases: list[str], telling: list[str], weak_ending: bool, ending_note: str, text: str) -> list[dict]:
    """The AI editor's verdict as issues. Quotes not found in the text are dropped, so a made-up quote cannot trigger a revision."""
    ai = [p for p in dict.fromkeys(ai_phrases) if p and p in text]
    tell = [t for t in dict.fromkeys(telling) if t and t in text]
    issues = []
    if ai:
        issues.append({"code": "ai_phrases" if len(ai) >= AI_PHRASES_HARD else "ai_phrase_few", "phrases": ai})
    if tell:
        issues.append({"code": "telling", "n": len(tell), "examples": tell[:3]})
    if weak_ending:
        issues.append({"code": "no_hook", "ending": ending_note})
    return _mark(issues)
