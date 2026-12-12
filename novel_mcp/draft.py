"""Draft checks that need no AI: length, web-serial style, AI-sounding phrases, repetition, the closing hook,
and departed characters showing up. Returns internal issue codes; presenter turns them into sentences.
hard issues trigger one automatic revision in the agent; soft ones are only shown to the author."""
import re
from collections import Counter

# shortcut: every threshold and word list below is a judgment call for English web serials, not measured;
# tune them once real episodes and reader feedback exist.
WORDS = (2000, 2500)          # target length
WORDS_OK = (1800, 3000)       # outside this range is a hard issue
LONG_SENTENCE = 35            # words
LONG_PARAGRAPH = 4            # sentences
TELLING = re.compile(
    r"\b(?:felt|feel|feels|feeling|was|were|is|are|became|grew)\s+(?:so\s+|very\s+|deeply\s+|incredibly\s+)?"
    r"(?:sad|angry|happy|afraid|scared|nervous|anxious|lonely|jealous|guilty|furious|terrified|heartbroken|overjoyed)\b",
    re.I)
AI_PHRASES = [
    "a testament to", "tapestry", "delve", "couldn't help but", "could not help but", "a mix of", "a mixture of",
    "sent shivers down", "breath she didn't know", "breath he didn't know", "unbeknownst", "little did",
    "palpable", "the weight of", "a sense of", "in that moment", "eyes glinting with", "a flicker of",
    "something shifted", "it was as if", "every fiber of",
]
WRAP_UP = re.compile(
    r"\b(?:and so|from that day|would never be the same|everything would be (?:fine|alright|okay)|"
    r"she realized that|he realized that|they realized that|in the end|at last,? (?:she|he|they) understood|"
    r"lesson|peace settled|all was well)\b", re.I)
HARD = {"too_short", "too_long", "no_hook", "departed_appears", "ai_phrases"}


def mentions(name: str, text: str) -> bool:
    # shortcut: Latin-letter names match as whole words, ignoring case ("Ann" is not in "Anne", "the Knight" matches
    # "The Knight"); other scripts, such as Korean names with attached particles, match as substrings.
    # Upgrade to proper tokenization if misses show up.
    if name.isascii():
        return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I) is not None
    return name in text


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?…])[\"”’']?\s+", text) if s.strip()]


def check(text: str, departed: list[dict] | None = None) -> list[dict]:
    """departed: [{"name", "state", "aliases"}] for characters dead or out of the story before this episode."""
    issues = []
    words = len(text.split())
    if words < WORDS_OK[0]:
        issues.append({"code": "too_short", "words": words, "target": WORDS})
    elif words > WORDS_OK[1]:
        issues.append({"code": "too_long", "words": words, "target": WORDS})

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    long_s = [s for p in paragraphs for s in _sentences(p) if len(s.split()) > LONG_SENTENCE]
    if long_s:
        issues.append({"code": "long_sentences", "n": len(long_s), "example": long_s[0][:120]})
    long_p = [p for p in paragraphs if len(_sentences(p)) > LONG_PARAGRAPH]
    if long_p:
        issues.append({"code": "long_paragraphs", "n": len(long_p), "example": long_p[0][:120]})

    telling = [m.group(0) for m in TELLING.finditer(text)]
    if telling:
        issues.append({"code": "telling", "n": len(telling), "examples": telling[:3]})

    low = text.lower()
    ai = [p for p in AI_PHRASES if p in low]
    if ai:
        issues.append({"code": "ai_phrases" if len(ai) >= 3 else "ai_phrase_few", "phrases": ai})

    tokens = re.findall(r"[a-z']+", low)
    grams = Counter(" ".join(tokens[i:i + 5]) for i in range(len(tokens) - 4))
    repeated = [g for g, n in grams.most_common(5) if n >= 3]
    if repeated:
        issues.append({"code": "repetition", "phrases": repeated[:3]})

    if paragraphs and WRAP_UP.search(" ".join(paragraphs[-2:])):
        issues.append({"code": "no_hook", "ending": paragraphs[-1][:120]})

    for d in departed or []:
        for n in [d["name"], *d.get("aliases", [])]:
            if len(n) >= 2 and mentions(n, text):
                issues.append({"code": "departed_appears", "name": d["name"], "state": d["state"]})
                break
    for i in issues:
        i["hard"] = i["code"] in HARD
    return issues
