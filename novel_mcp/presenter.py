"""Builds the sentences people see. Never puts internal ids, code values or field names into them."""
from pydantic import ValidationError

TIER = {"main": "Lead", "support": "Supporting", "extra": "Minor"}
STATE = {"active": "Active", "exited": "Left the story", "dead": "Dead"}
FACET = {"reveal": "Revealed trait", "change": "Changed trait"}
FIELD = {
    "summary": "episode summary", "author": "writer", "picked_by": "who picked the direction",
    "characters_present": "characters present", "new_entities": "new entries", "events": "events", "changes": "changes",
    "facets": "character traits", "name": "name", "type": "type", "key": "event name", "kind": "type",
    "subject": "who", "object": "toward whom", "value": "value", "item": "item", "to": "destination", "from": "origin",
    "trigger": "cause", "char": "character", "text": "text", "participants": "participants", "causes": "causes",
    "owner": "owner", "note": "description",
}
REASON = {
    "unknown": "'{name}' could not be found",
    "unknown_event": "the cause event was not found in this episode",
    "not_owner": "'{name}' does not hold that item",
}
REJECTED = {
    "no_work": "This story could not be found. Please create it first.",
    "no_character": "The character '{name}' could not be found.",
    "ep_gap": "Episode {expected} has not been recorded yet, so episode {got} cannot be recorded.",
    "prev_missing": "Episode {missing} has not been recorded yet. Please record episode {missing} first.",
    "bad_action": "That request cannot be done.",
    "need_name": "Please give the character's name.",
    "need_title": "Please give the story a title.",
    "no_episode": "Episode {ep} has not been recorded yet.",
    "no_pending": "There is nothing to approve here.",
}
DB_DOWN = "Could not reach the story records. Please try again in a moment."
UNKNOWN_ERROR = "Something went wrong, so nothing from this request was saved."


def rejected(code: str, params: dict) -> str:
    return REJECTED.get(code, UNKNOWN_ERROR).format(**params)


def validation(err: ValidationError) -> str:
    lines = []
    for e in err.errors():
        where = " ".join(f"#{p + 1}" if isinstance(p, int) else FIELD.get(p, "entry") for p in e["loc"]) or "input"
        msg = str(e.get("msg", ""))
        if "missing:" in msg:
            fields = ", ".join(FIELD.get(f, "entry") for f in msg.split("missing:")[1].split(","))
            lines.append(f"{where} is missing: {fields}.")
        elif "change_needs_trigger" in msg:
            lines.append(f"{where}: a changed trait needs the event that caused it.")
        elif "bad_status" in msg:
            lines.append(f"{where}: status must be Active, Left the story or Dead.")
        elif "bad_role" in msg:
            lines.append(f"{where}: role must be Lead, Supporting or Minor.")
        elif "dup_event_key" in msg:
            lines.append("Two events share a name. Please give each event its own name.")
        elif e["type"] == "missing":
            lines.append(f"{where} is missing.")
        elif e["type"] == "string_too_short":
            lines.append(f"{where} is empty.")
        elif e["type"] == "literal_error":
            lines.append(f"{where} has a value that is not allowed.")
        else:
            lines.append(f"{where} is in the wrong format.")
    return "The record was not saved because its format has problems.\n" + "\n".join(f"- {x}" for x in lines)


def work_created(d: dict) -> str:
    return f"Created the story '{d['title']}'."


def work(d: dict) -> str:
    chars = ", ".join(f"{c['name']} ({TIER.get(c['tier'], 'Character')})" for c in d["characters"]) or "none"
    last = f"recorded up to episode {d['last_ep']}" if d["last_ep"] else "no episodes recorded yet"
    return f"'{d['title']}' ({d['genre']}, {d['target_eps']} episodes planned), {last}.\nCharacters: {chars}"


def character_saved(d: dict) -> str:
    return f"{'Added' if d['created'] else 'Updated'} the character '{d['name']}'."


def character(c: dict) -> str:
    head = f"{c['name']} ({TIER.get(c['tier'], 'Character')})" + (f", as of episode {c['ep']}" if c["ep"] else "")
    lines = [head]
    if c.get("status") and c["status"] != "active":
        lines.append(f"Status: {STATE[c['status']]}")
    if c.get("location"):
        lines.append(f"Location: {c['location']}")
    p = c.get("personality") or {}
    if p.get("core"):
        lines.append(f"Personality: {p['core']}")
    if p.get("speech"):
        lines.append(f"Voice: {p['speech']}")
    if c.get("portrait"):
        lines.append(f"Current portrait (written in episode {c['portrait']['ep']}): {c['portrait']['text']}")
    if c["facets"]:
        lines.append("Growth record")
        for f in c["facets"]:
            cause = f" (because: {f['cause']})" if f.get("cause") else ""
            lines.append(f"- Episode {f['ep']}, {FACET[f['type']].lower()}: {f['text']}{cause}")
    return "\n".join(lines)


def relations(rows: list[dict], ep: int) -> str:
    if not rows:
        return f"No relationships recorded as of episode {ep}."
    return f"Relationships as of episode {ep}\n" + "\n".join(
        f"- {r['a']} → {r['b']}: {r['state']} (since episode {r['since']})" for r in rows)


def items(rows: list[dict], ep: int) -> str:
    if not rows:
        return f"No items recorded as of episode {ep}."
    return f"Items as of episode {ep}\n" + "\n".join(
        f"- {r['item']}: {r['owner']} (since episode {r['since']})" if r["owner"] else f"- {r['item']}: no owner" for r in rows
    )


def commit_checks(out: dict) -> list[str]:
    """Things the author should look at: likely omissions, departed characters reappearing, parts not saved."""
    checks = [f"\"{m['seen_as']}\" appears in the text but is not listed among this episode's characters." for m in out.get("missing", [])]
    checks += [f"{g['name']} is already {'dead' if g['state'] == 'dead' else 'out of the story'} but appears in this episode. Unless it is a flashback, record their return."
               for g in out.get("gone_appears", [])]
    checks += [f"Skipped one {r['what']} because {REASON[r['reason']].format(name=r['name'])}." for r in out.get("rejected", [])]
    return checks


def commit_pending(out: dict) -> list[dict]:
    """AI-made things waiting for the author's approval. key is only for the approval call, never shown."""
    promoted = {p["name"] for p in out.get("promoted", [])}
    items = [{"key": c["id"], "label": f"New character: {c['name']} ({TIER['support'] if c['name'] in promoted else TIER['extra']})"
              + (f" - {c['note']}" if c.get("note") else "")}
             for c in out.get("new_characters", [])]
    items += [{"key": p["id"], "label": f"Rewritten portrait of {p['who']}"} for p in out.get("portraits", [])]
    return items


def review(d: dict) -> str:
    what = f"the character '{d['name']}'" if d["kind"] == "Character" else f"the portrait of {d['name']}"
    return f"{'Approved' if d['approve'] else 'Rejected'} {what}."


def draft_issue(i: dict) -> str:
    c = i["code"]
    if c in ("too_short", "too_long"):
        lo, hi = i["target"]
        return f"The episode is {i['words']:,} words; aim for {lo:,} to {hi:,}."
    if c == "long_sentences":
        return f"{i['n']} sentence(s) run long for a phone screen. One starts: {i['example']}..."
    if c == "long_paragraphs":
        return f"{i['n']} paragraph(s) are long blocks; break them up. One starts: {i['example']}..."
    if c == "telling":
        return "Emotions are named instead of shown: " + " / ".join(i["examples"])
    if c in ("ai_phrases", "ai_phrase_few"):
        return "Phrases readers often see as AI-written: " + " / ".join(i["phrases"])
    if c == "repetition":
        return "Repeated wording: " + " / ".join(i["phrases"])
    if c == "no_hook":
        return "The ending does not leave readers wanting the next episode" + (f": {i['ending']}" if i["ending"] else ".")
    if c == "departed_appears":
        return f"{i['name']} is {'dead' if i['state'] == 'dead' else 'out of the story'} but is named in the draft. Fine for a memory; otherwise record their return."
    return "Something in the draft needs a look."


def draft(issues: list[dict]) -> str:
    if not issues:
        return "The draft passed every check."
    return "\n".join(["Draft check:"] + [f"- {draft_issue(i)}" for i in issues])


def checklist(d: dict) -> str:
    """Self-review checklist built from each character's personality, voice and never-does."""
    L = [f"Before saving episode {d['ep']}, check the draft against each character:"]
    for c in d["characters"]:
        p = c.get("personality") or {}
        if p.get("core"):
            L.append(f"- Does {c['name']} act like this: {p['core']}?")
        if p.get("speech"):
            L.append(f"- Does {c['name']} sound like this: {p['speech']}?")
        for n in c.get("never") or []:
            L.append(f"- {c['name']} never does this. Does the draft avoid it? {n}")
    if len(L) == 1:
        L.append("- No personality, voice or never-does notes are recorded yet.")
    L += ["- Does any phrase read like a stock AI cliché (\"a testament to\", \"a flicker of\", \"the weight of\")?",
          "- Is any emotion named (\"she was sad\") where an action, a line of dialogue or a sensation could show it?",
          "- Does the last scene leave a question open, or does it wrap up and moralize?",
          "Fix any line that fails, keep the plot, and only then record the episode."]
    return "\n".join(L)


def tier_label(tier: str) -> str:
    return TIER.get(tier, "Character")


def commit(out: dict) -> str:
    ep = out["ep"]
    if out.get("already"):
        return f"Episode {ep} was already recorded, so nothing changed."
    L = [f"Recorded episode {ep}."]

    def add(label, items):
        if items:
            L.append(f"- {label}: " + ", ".join(items))

    add("New characters", [f"{c['name']} ({TIER['extra']})" for c in out["new_characters"]])
    add("New items", [i["name"] for i in out["new_items"]])
    add("New places", [i["name"] for i in out["new_locations"]])
    add("Matched to existing", [m["name"] for m in out["merged"]])
    add("Promoted to supporting", [f"{p['name']} ({'appeared again' if p['reappeared'] else 'now tied to a lead'})" for p in out["promoted"]])
    add("Relationship changes", [f"{r['a']} → {r['b']} \"{r['state']}\"" for r in out["relations"]])
    add("Items changing hands", [f"{m['item']} ({m['from']} → {m['to']})" if m["from"] else f"{m['item']} (held by {m['to']})" for m in out["item_moves"]])
    add("Moves", [f"{m['who']} → {m['to']}" for m in out["moves"]])
    add("Status changes", [f"{s['who']}: {STATE[s['state']]}" for s in out["statuses"]])
    add("Role changes", [f"{r['who']}: {TIER[r['from']]} → {TIER[r['to']]}" for r in out.get("roles", [])])
    for kind in ("reveal", "change"):
        add(FACET[kind] + "s", [f"{f['who']} \"{f['text']}\"" for f in out["facets"] if f["type"] == kind])
    add("Portraits rewritten", [p["who"] for p in out.get("portraits", [])])
    if out.get("portrait_due"):
        L.append("Worth doing next:")
        L += [f"- {d['name']} has gained {d['n']} new traits since their portrait was last written. Rewrite the portrait to fold them in." for d in out["portrait_due"]]
    checks = commit_checks(out)
    if checks:
        L.append("Please check:")
        L += [f"- {c}" for c in checks]
    return "\n".join(L)


def commit_happened(out: dict) -> str:
    """Only what happened in this episode, without the items to check."""
    return commit({**out, "missing": [], "gone_appears": [], "rejected": []})


CONTEXT_LIMIT = 16000  # shortcut: limited by characters, not tokens (about 4 characters per English token); tune after measuring


def _char_lines(c: dict, brief: bool, facet_cap: int | None) -> tuple[list[str], int]:
    """Context lines for one character. brief gives a one-line gist. Also returns how many traits were cut."""
    p = c.get("personality") or {}
    arc = c.get("arc") or {}
    head = f"- {c['name']} ({TIER.get(c['tier'], 'Character')})" + (f", now {STATE[c['status']].lower()}" if c["status"] != "active" else "") + (f", at {c['location']}" if c.get("location") else "")
    if brief:
        gist = " / ".join(v for v in (p.get("core"), p.get("speech"), c.get("note")) if v)
        return [head + (f": {gist}" if gist else "")], len(c["facets"])
    L = [head]
    for label, val in (("Personality", p.get("core")), ("Inner self", p.get("inner")), ("Voice", p.get("speech")),
                       ("Growth direction", arc.get("direction")), ("First impression", c.get("note"))):
        if val:
            L.append(f"  {label}: {val}")
    for s in p.get("situational") or []:
        L.append(f"  When {s['when']}: {s['behavior']}")
    if c.get("never"):
        L.append("  Never does: " + ", ".join(c["never"]))
    if c.get("portrait"):
        L.append(f"  Current portrait (episode {c['portrait']['ep']}): {c['portrait']['text']}")
    facets = c["facets"] if facet_cap is None else c["facets"][-facet_cap:]
    for f in facets:
        L.append(f"  Episode {f['ep']}, {FACET[f['type']].lower()}: {f['text']}")
    return L, len(c["facets"]) - len(facets)


def context(d: dict) -> str:
    """Writing context, read by the writing AI.
    When it overflows, information is shrunk step by step instead of silently dropped, and anything shrunk is
    listed under [Omitted] so the AI can look it up with the state tool."""
    w = d["work"]
    # (recent episodes, minor brief, trait cap, supporting brief, include relations and items)
    levels = [(3, False, None, False, True), (2, False, None, False, True), (2, True, None, False, True),
              (2, True, 3, False, True), (2, True, 3, True, True), (2, True, 0, True, False)]
    for recent_n, extra_brief, facet_cap, support_brief, with_state in levels:
        L = [f"[Story] {w['title']} ({w['genre']}). Writing episode {d['ep']} of {w['target_eps']}."]
        omitted = []
        recent = d["recent"][-recent_n:]
        if recent:
            L.append("[Recent episodes]")
            L += [f"- Episode {r['no']}: {r['summary']}" for r in recent]
        if len(recent) < len(d["recent"]):
            omitted.append(f"summary of episode {d['recent'][0]['no']}")
        if with_state and d["relations"]:
            L.append("[Current relationships]")
            L += [f"- {r['a']} → {r['b']}: {r['state']}" for r in d["relations"]]
        if with_state and d["items"]:
            L.append("[Items held]")
            L += [f"- {i['owner']}: {i['item']}" for i in d["items"]]
        if not with_state and (d["relations"] or d["items"]):
            omitted.append(f"{len(d['relations'])} relationships, {len(d['items'])} items held")
        if d["characters"]:
            L.append("[Characters likely to appear]")
            cut = 0
            for c in d["characters"]:
                brief = (extra_brief and c["tier"] == "extra") or (support_brief and c["tier"] == "support")
                lines, n = _char_lines(c, brief, facet_cap)
                L += lines
                cut += n
            if cut:
                omitted.append(f"{cut} character growth entries")
        if d["unknown"]:
            L.append("[Note] Not registered yet: " + ", ".join(d["unknown"]))
        if omitted:
            L.append("[Omitted] " + ", ".join(omitted) + ". Look them up with the state tool if needed.")
        text = "\n".join(L)
        if len(text) <= CONTEXT_LIMIT:
            return text
    note = "\n[Omitted] The context was too long, so the end was cut. Look up characters with the state tool if needed."
    return text[: CONTEXT_LIMIT - len(note)] + note
