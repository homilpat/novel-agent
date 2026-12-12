"""사람에게 보여 줄 문장을 만든다. 내부 id, 영어 코드값, 필드명을 문장에 넣지 않는다."""
from pydantic import ValidationError

TIER = {"main": "주연", "support": "조연", "extra": "단역"}
STATE = {"active": "활동 중", "exited": "퇴장", "dead": "사망"}
FACET = {"reveal": "드러난 면", "change": "달라진 면"}
FIELD = {
    "summary": "줄거리 요약", "author": "본문 작성자", "picked_by": "전개를 고른 사람",
    "characters_present": "등장인물", "new_entities": "새 항목", "events": "사건", "changes": "변경",
    "facets": "인물의 면", "name": "이름", "type": "종류", "key": "사건 이름", "kind": "종류",
    "subject": "주체", "object": "대상", "value": "값", "item": "소품", "to": "도착", "from": "출발",
    "trigger": "계기", "char": "인물", "text": "내용", "participants": "참여자", "causes": "원인",
    "owner": "소유자", "note": "설명",
}
REASON = {
    "unknown": "'{name}'을(를) 찾지 못해서",
    "unknown_event": "계기로 적은 사건을 이번 화에서 찾지 못해서",
    "not_owner": "'{name}'이(가) 그 소품을 갖고 있지 않아서",
}
REJECTED = {
    "no_work": "작품을 찾지 못했어요. 작품을 먼저 만들어 주세요.",
    "no_character": "'{name}' 인물을 찾지 못했어요.",
    "ep_gap": "아직 {expected}화가 기록되지 않아서 {got}화를 기록할 수 없어요.",
    "prev_missing": "아직 {missing}화가 기록되지 않았어요. 먼저 {missing}화를 기록해 주세요.",
    "bad_action": "할 수 없는 요청이에요.",
    "need_name": "인물 이름을 알려 주세요.",
    "need_title": "작품 제목을 알려 주세요.",
    "no_episode": "{ep}화는 아직 기록되지 않았어요.",
    "no_pending": "승인할 항목을 찾지 못했어요.",
}
DB_DOWN = "기록 저장소에 연결하지 못했어요. 잠시 후 다시 시도해 주세요."
UNKNOWN_ERROR = "처리 중 문제가 생겨 이번 요청은 저장하지 않았어요."


def rejected(code: str, params: dict) -> str:
    return REJECTED.get(code, UNKNOWN_ERROR).format(**params)


def validation(err: ValidationError) -> str:
    lines = []
    for e in err.errors():
        where = " ".join(f"{p + 1}번" if isinstance(p, int) else FIELD.get(p, "항목") for p in e["loc"]) or "입력"
        msg = str(e.get("msg", ""))
        if "missing:" in msg:
            fields = ", ".join(FIELD.get(f, "항목") for f in msg.split("missing:")[1].split(","))
            lines.append(f"{where}에 {fields}이(가) 빠졌어요.")
        elif "change_needs_trigger" in msg:
            lines.append(f"{where}: 달라진 면에는 계기가 된 사건이 필요해요.")
        elif "bad_status" in msg:
            lines.append(f"{where}: 상태는 활동 중, 퇴장, 사망 중 하나여야 해요.")
        elif "bad_role" in msg:
            lines.append(f"{where}: 역할은 주연, 조연, 단역 중 하나여야 해요.")
        elif "dup_event_key" in msg:
            lines.append("사건 이름이 겹쳐요. 사건마다 다른 이름을 붙여 주세요.")
        elif e["type"] == "missing":
            lines.append(f"{where}이(가) 빠졌어요.")
        elif e["type"] == "string_too_short":
            lines.append(f"{where}이(가) 비어 있어요.")
        elif e["type"] == "literal_error":
            lines.append(f"{where}에 쓸 수 없는 값이 들어 있어요.")
        else:
            lines.append(f"{where}의 형식이 맞지 않아요.")
    return "기록 형식에 문제가 있어서 저장하지 않았어요.\n" + "\n".join(f"- {x}" for x in lines)


def work_created(d: dict) -> str:
    return f"'{d['title']}' 작품을 만들었어요."


def work(d: dict) -> str:
    chars = ", ".join(f"{c['name']}({TIER.get(c['tier'], c['tier'])})" for c in d["characters"]) or "없음"
    last = f"{d['last_ep']}화까지 기록됨" if d["last_ep"] else "아직 기록된 화 없음"
    return f"'{d['title']}' ({d['genre']}, 목표 {d['target_eps']}화). {last}.\n인물: {chars}"


def character_saved(d: dict) -> str:
    return f"'{d['name']}' 인물을 {'등록' if d['created'] else '수정'}했어요."


def character(c: dict) -> str:
    head = f"{c['name']} ({TIER.get(c['tier'], c['tier'])}), {c['ep']}화 시점" if c["ep"] else f"{c['name']} ({TIER.get(c['tier'], c['tier'])})"
    lines = [head]
    if c.get("status") and c["status"] != "active":
        lines.append(f"상태: {STATE[c['status']]}")
    if c.get("location"):
        lines.append(f"위치: {c['location']}")
    p = c.get("personality") or {}
    if p.get("core"):
        lines.append(f"성격: {p['core']}")
    if p.get("speech"):
        lines.append(f"말투: {p['speech']}")
    if c.get("portrait"):
        lines.append(f"현재 인물상 ({c['portrait']['ep']}화에 정리): {c['portrait']['text']}")
    if c["facets"]:
        lines.append("성장 기록")
        for f in c["facets"]:
            cause = f" (계기: {f['cause']})" if f.get("cause") else ""
            lines.append(f"- {f['ep']}화 {FACET[f['type']]}: {f['text']}{cause}")
    return "\n".join(lines)


def relations(rows: list[dict], ep: int) -> str:
    if not rows:
        return f"{ep}화 시점에 기록된 관계가 없어요."
    return f"{ep}화 시점 관계\n" + "\n".join(f"- {r['a']} → {r['b']}: {r['state']} ({r['since']}화부터)" for r in rows)


def items(rows: list[dict], ep: int) -> str:
    if not rows:
        return f"{ep}화 시점에 기록된 소품이 없어요."
    return f"{ep}화 시점 소품\n" + "\n".join(
        f"- {r['item']}: {r['owner']} ({r['since']}화부터)" if r["owner"] else f"- {r['item']}: 주인 없음" for r in rows
    )


def commit_checks(out: dict) -> list[str]:
    """작가가 확인해야 할 문장들 (누락 의심, 퇴장 인물 재등장, 저장하지 못한 것)."""
    checks = [f"본문에 \"{m['seen_as']}\"이(가) 나오는데 이번 화 등장인물에 없어요." for m in out.get("missing", [])]
    checks += [f"{g['name']}은(는) 이미 {STATE[g['state']]} 상태인데 이번 화에 나와요. 회상이 아니라면 복귀 기록이 필요해요." for g in out.get("gone_appears", [])]
    checks += [f"{REASON[r['reason']].format(name=r['name'])} {r['what']} 1건을 빼고 기록했어요." for r in out.get("rejected", [])]
    return checks


def commit_pending(out: dict) -> list[dict]:
    """작가 승인을 기다리는 AI 생성물. key는 승인 요청에만 쓰고 화면에 표시하지 않는다."""
    promoted = {p["name"] for p in out.get("promoted", [])}
    items = [{"key": c["id"], "label": f"새 인물: {c['name']} ({'조연' if c['name'] in promoted else '단역'})"
              + (f" - {c['note']}" if c.get("note") else "")}
             for c in out.get("new_characters", [])]
    items += [{"key": p["id"], "label": f"{p['who']}의 인물상 정리"} for p in out.get("portraits", [])]
    return items


def review(d: dict) -> str:
    what = f"'{d['name']}' 인물" if d["kind"] == "Character" else f"{d['name']}의 인물상"
    return f"{what}을(를) {'승인' if d['approve'] else '거절'}했어요."


def tier_label(tier: str) -> str:
    return TIER.get(tier, "인물")


def commit(out: dict) -> str:
    ep = out["ep"]
    if out.get("already"):
        return f"{ep}화는 이미 기록되어 있어서 바꾸지 않았어요."
    L = [f"{ep}화를 기록했어요."]

    def add(label, items):
        if items:
            L.append(f"- {label}: " + ", ".join(items))

    add("새 인물", [f"{c['name']} (단역)" for c in out["new_characters"]])
    add("새 소품", [i["name"] for i in out["new_items"]])
    add("새 장소", [i["name"] for i in out["new_locations"]])
    add("이미 있는 것으로 처리", [m["name"] for m in out["merged"]])
    add("조연으로 올라간 인물", [f"{p['name']} ({'다시 등장' if p['reappeared'] else '주연과 관계가 생김'})" for p in out["promoted"]])
    add("관계 변화", [f"{r['a']} → {r['b']} \"{r['state']}\"" for r in out["relations"]])
    add("소품 이동", [f"{m['item']} ({m['from']} → {m['to']})" if m["from"] else f"{m['item']} ({m['to']} 소유)" for m in out["item_moves"]])
    add("위치 이동", [f"{m['who']} → {m['to']}" for m in out["moves"]])
    add("상태 변화", [f"{s['who']} {STATE[s['state']]}" for s in out["statuses"]])
    add("역할 변화", [f"{r['who']} {TIER[r['from']]} → {TIER[r['to']]}" for r in out.get("roles", [])])
    for kind in ("reveal", "change"):
        add(FACET[kind], [f"{f['who']} \"{f['text']}\"" for f in out["facets"] if f["type"] == kind])
    add("인물상을 새로 정리함", [p["who"] for p in out.get("portraits", [])])
    if out.get("portrait_due"):
        L.append("정리하면 좋아요:")
        L += [f"- {d['name']}은(는) 인물상을 정리한 뒤 새로운 면이 {d['n']}개 쌓였어요. 지금까지의 변화를 녹여 인물상을 다시 써 주세요." for d in out["portrait_due"]]
    checks = commit_checks(out)
    if checks:
        L.append("확인해 주세요:")
        L += [f"- {c}" for c in checks]
    return "\n".join(L)


def commit_happened(out: dict) -> str:
    """확인 항목을 뺀, 이번 화에서 생긴 것만."""
    return commit({**out, "missing": [], "gone_appears": [], "rejected": []})


CONTEXT_LIMIT = 6000  # shortcut: 토큰 대신 글자 수로 제한. 실제 토큰 수를 재면 조정


def _char_lines(c: dict, brief: bool, facet_cap: int | None) -> tuple[list[str], int]:
    """인물 한 명의 맥락 줄. brief면 한 줄 요약만. 잘라 낸 면의 개수를 함께 돌려준다."""
    p = c.get("personality") or {}
    arc = c.get("arc") or {}
    head = f"- {c['name']} ({TIER.get(c['tier'], c['tier'])})" + (f", 현재 {STATE[c['status']]}" if c["status"] != "active" else "") + (f", 위치: {c['location']}" if c.get("location") else "")
    if brief:
        gist = " / ".join(v for v in (p.get("core"), p.get("speech"), c.get("note")) if v)
        return [head + (f": {gist}" if gist else "")], len(c["facets"])
    L = [head]
    for label, val in (("성격", p.get("core")), ("속마음", p.get("inner")), ("말투", p.get("speech")), ("성장 방향", arc.get("direction")), ("첫인상", c.get("note"))):
        if val:
            L.append(f"  {label}: {val}")
    for s in p.get("situational") or []:
        L.append(f"  {s['when']}일 때: {s['behavior']}")
    if c.get("never"):
        L.append("  하지 않는 행동: " + ", ".join(c["never"]))
    if c.get("portrait"):
        L.append(f"  현재 인물상({c['portrait']['ep']}화 정리): {c['portrait']['text']}")
    facets = c["facets"] if facet_cap is None else c["facets"][-facet_cap:]
    for f in facets:
        L.append(f"  {f['ep']}화 {FACET[f['type']]}: {f['text']}")
    return L, len(c["facets"]) - len(facets)


def context(d: dict) -> str:
    """집필용 맥락. 호스트 AI가 읽는다.
    넘치면 정보를 말없이 버리지 않고 단계적으로 줄이며, 줄인 것은 [생략됨]에 적어 state로 조회하게 한다."""
    w = d["work"]
    # (최근 화 수, 단역 요약, 면 상한, 조연 요약, 관계와 소지품 포함)
    levels = [(3, False, None, False, True), (2, False, None, False, True), (2, True, None, False, True),
              (2, True, 3, False, True), (2, True, 3, True, True), (2, True, 0, True, False)]
    for recent_n, extra_brief, facet_cap, support_brief, with_state in levels:
        L = [f"[진행] {w['title']} ({w['genre']}). 이번은 {d['ep']}화, 목표 {w['target_eps']}화."]
        omitted = []
        recent = d["recent"][-recent_n:]
        if recent:
            L.append("[최근 흐름]")
            L += [f"- {r['no']}화: {r['summary']}" for r in recent]
        if len(recent) < len(d["recent"]):
            omitted.append(f"{d['recent'][0]['no']}화 요약")
        if with_state and d["relations"]:
            L.append("[현재 관계]")
            L += [f"- {r['a']} → {r['b']}: {r['state']}" for r in d["relations"]]
        if with_state and d["items"]:
            L.append("[소지품]")
            L += [f"- {i['owner']}: {i['item']}" for i in d["items"]]
        if not with_state and (d["relations"] or d["items"]):
            omitted.append(f"관계 {len(d['relations'])}건, 소지품 {len(d['items'])}건")
        if d["characters"]:
            L.append("[등장 예정 인물]")
            cut = 0
            for c in d["characters"]:
                brief = (extra_brief and c["tier"] == "extra") or (support_brief and c["tier"] == "support")
                lines, n = _char_lines(c, brief, facet_cap)
                L += lines
                cut += n
            if cut:
                omitted.append(f"인물의 성장 기록 {cut}개")
        if d["unknown"]:
            L.append("[참고] 아직 등록되지 않은 인물: " + ", ".join(d["unknown"]))
        if omitted:
            L.append("[생략됨] " + ", ".join(omitted) + ". 필요하면 state 도구로 조회하세요.")
        text = "\n".join(L)
        if len(text) <= CONTEXT_LIMIT:
            return text
    note = "\n[생략됨] 맥락이 너무 길어 뒷부분을 잘랐어요. 필요한 인물은 state 도구로 조회하세요."
    return text[: CONTEXT_LIMIT - len(note)] + note
