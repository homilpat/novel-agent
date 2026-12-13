"""Neo4j reads and writes. All Cypher lives in this file. Results are returned as dicts; no sentences are built here."""
import json
import os
import secrets
import string

from neo4j import GraphDatabase
from neo4j.exceptions import ServiceUnavailable

from .draft import mentions as _mentions
from .schema import Extraction


class Rejected(Exception):
    """Raised when the whole request cannot be accepted. The presenter turns code and params into a sentence."""

    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code = code
        self.params = params


_driver = None


def driver():
    global _driver
    if _driver is None:
        if not os.environ.get("NEO4J_PASSWORD"):
            raise ServiceUnavailable("NEO4J_PASSWORD not set")
        _driver = GraphDatabase.driver(
            os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
            auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]),
            notifications_min_severity="OFF",
        )
        init_schema()
    return _driver


def _write(fn, *args):
    with driver().session() as s:
        return s.execute_write(fn, *args)


def _read(fn, *args):
    with driver().session() as s:
        return s.execute_read(fn, *args)


def init_schema():
    stmts = [
        f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE (n.work_id, n.id) IS UNIQUE"
        for label in ("Character", "Item", "Location", "Episode", "Event", "Change", "Facet", "Portrait")
    ] + [
        "CREATE CONSTRAINT IF NOT EXISTS FOR (w:Work) REQUIRE w.work_id IS UNIQUE",
        "CREATE INDEX IF NOT EXISTS FOR (a:Alias) ON (a.work_id, a.name)",
    ]
    with _driver.session() as s:
        for q in stmts:
            s.run(q)


# ---------- State edge rules: Change kind -> (relation, source label, target label, closing scope, properties) ----------
# Closing scope: pair = between the same two nodes, source = everything on the source node, target = everything on the target node
STATE_RULES = {
    "relation": ("RELATES", "Character", "Character", "pair", lambda c: {"state": c["value"]}),
    "item_move": ("OWNS", "Character", "Item", "target", lambda c: {}),
    "move": ("LOCATED", "Character", "Location", "source", lambda c: {}),
    "status": ("STATUS", "Character", "Episode", "source", lambda c: {"state": c["value"]}),
    # Roles (main, support, extra) can also change per episode. There is no separate target node, so it points at the character itself
    "role": ("ROLE", "Character", "Character", "source", lambda c: {"state": c["value"]}),
}
STATE_RELS = "|".join(r[0] for r in STATE_RULES.values())


def apply_change(tx, w: str, c: dict):
    """Apply one Change to the state edges. Shared by commit and rebuild."""
    rel, sl, tl, scope, props = STATE_RULES[c["kind"]]
    close = {
        "pair": f"MATCH (s:{sl} {{work_id:$w, id:$s}})-[r:{rel}]->(t:{tl} {{work_id:$w, id:$t}})",
        "source": f"MATCH (s:{sl} {{work_id:$w, id:$s}})-[r:{rel}]->()",
        "target": f"MATCH ()-[r:{rel}]->(t:{tl} {{work_id:$w, id:$t}})",
    }[scope]
    p = {"w": w, "s": c["subject_id"], "t": c["object_id"], "ep": c["ep"], "cid": c["id"]}
    tx.run(close + " WHERE r.to_ep IS NULL SET r.to_ep = $ep", p)
    tx.run(
        f"MATCH (s:{sl} {{work_id:$w, id:$s}}), (t:{tl} {{work_id:$w, id:$t}}) "
        f"CREATE (s)-[r:{rel} {{from_ep:$ep, via_change:$cid}}]->(t) SET r += $props",
        {**p, "props": props(c)},
    )
    if c["kind"] == "role":  # c.tier is a copy so the current role can be read directly
        tx.run("MATCH (s:Character {work_id:$w, id:$s}) SET s.tier = $v", w=w, s=c["subject_id"], v=c["value"])


def record_change(tx, w: str, c: dict, key: str, trigger: str | None = None):
    """Store a Change node and apply it to the state edges. Shared by episode commits and author edits."""
    tx.run("MERGE (c:Change {work_id:$w, idempotency_key:$key}) ON CREATE SET c += $props, c.status = 'applied'",
           w=w, key=key, props=c)
    tx.run("MATCH (c:Change {work_id:$w, id:$c}), (e:Episode {work_id:$w, no:$ep}) MERGE (c)-[:IN_EPISODE]->(e)",
           w=w, c=c["id"], ep=c["ep"])
    for rel, nid in (("SUBJECT", c["subject_id"]), ("OBJECT", c["object_id"]), ("FROM", c.get("from_id"))):
        if nid:
            tx.run(f"MATCH (c:Change {{work_id:$w, id:$c}}), (n {{work_id:$w, id:$n}}) MERGE (c)-[:{rel}]->(n)",
                   w=w, c=c["id"], n=nid)
    if trigger:
        tx.run("MATCH (v:Event {work_id:$w, id:$v}), (c:Change {work_id:$w, id:$c}) MERGE (v)-[:TRIGGERS]->(c)",
               w=w, v=trigger, c=c["id"])
    apply_change(tx, w, c)


def set_role(tx, w: str, cid: str, tier: str, ep: int):
    """Change a role outside an episode commit (registration, author edit). Treated as happening after that episode's record."""
    n = _next_seq(tx, w, "role")
    c = {"id": f"ch{ep}_r{n}", "kind": "role", "subject_id": cid, "object_id": cid, "from_id": None,
         "value": tier, "ep": ep, "seq": 1000 + n}
    record_change(tx, w, c, key=f"{w}:{ep}:r{n}")


def rebuild(w: str):
    """Delete all state edges and re-apply the applied Changes in order of episode, then sequence number."""

    def tx_fn(tx):
        tx.run(f"MATCH (n {{work_id:$w}})-[r:{STATE_RELS}]->() DELETE r", w=w)
        rows = tx.run(
            "MATCH (c:Change {work_id:$w, status:'applied'}) RETURN c ORDER BY c.ep, c.seq", w=w
        ).data()
        for row in rows:
            apply_change(tx, w, row["c"])
        return len(rows)

    return _write(tx_fn)


# ---------- Common ----------
def _next_seq(tx, w: str, prefix: str) -> int:
    return tx.run(
        "MERGE (s:Seq {work_id:$w, prefix:$p}) SET s.n = coalesce(s.n, 0) + 1 RETURN s.n AS n",
        w=w, p=prefix,
    ).single()["n"]


def _require_work(tx, w: str) -> dict:
    rec = tx.run("MATCH (w:Work {work_id:$w}) RETURN w", w=w).single()
    if rec is None:
        raise Rejected("no_work")
    return dict(rec["w"])


def _last_ep(tx, w: str) -> int:
    return tx.run("MATCH (e:Episode {work_id:$w}) RETURN max(e.no) AS n", w=w).single()["n"] or 0


def _at(var: str) -> str:
    return f"{var}.from_ep <= $ep AND ({var}.to_ep IS NULL OR {var}.to_ep > $ep)"


ROLE_AT = (f"OPTIONAL MATCH (c)-[ro:ROLE]->() WHERE {_at('ro')} "
           f"OPTIONAL MATCH (c)-[st:STATUS]->() WHERE {_at('st')} ")


def _names(tx, w: str) -> dict:
    """Name or alias -> node info. Covers characters, items, and locations."""
    out = {"Character": {}, "Item": {}, "Location": {}, "chars": {}}
    for row in tx.run(
        "MATCH (c:Character {work_id:$w}) OPTIONAL MATCH (c)-[:ALSO_KNOWN_AS]->(a:Alias) "
        "RETURN c.id AS id, c.name AS name, c.tier AS tier, collect(a.name) AS aliases", w=w
    ):
        out["chars"][row["id"]] = dict(row)
        for n in [row["name"], *row["aliases"]]:
            out["Character"][n] = row["id"]
    for row in tx.run("MATCH (n {work_id:$w}) WHERE n:Item OR n:Location RETURN labels(n)[0] AS l, n.id AS id, n.name AS name", w=w):
        out[row["l"]][row["name"]] = row["id"]
    return out




def log_call(w: str, tool: str, summary: str):
    def tx_fn(tx):
        tx.run(
            "MATCH (w:Work {work_id:$w}) CREATE (t:ToolCall {work_id:$w, tool:$tool, summary:$s, ts:datetime()}) "
            "CREATE (w)-[:LOGGED]->(t)", w=w, tool=tool, s=summary,
        )

    _write(tx_fn)


# ---------- Work ----------
def _new_work_id() -> str:
    return "w" + "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(6))


def create_work(title: str, genre: str, target_eps: int, logline: str) -> dict:
    w = _new_work_id()

    def tx_fn(tx):
        tx.run(
            "CREATE (:Work {work_id:$w, title:$t, genre:$g, target_eps:$n, logline:$l})",
            w=w, t=title, g=genre, n=target_eps, l=logline,
        )

    _write(tx_fn)
    return {"work_id": w, "title": title}


def copy_work(src: str) -> dict:
    """Copies a whole work (every node with its work_id, and the relationships between them) under a new id.
    Gives each demo visitor their own copy of the sample serial, so the sample itself never changes."""
    w = _new_work_id()

    def tx_fn(tx):
        nodes = tx.run("MATCH (n {work_id:$s}) RETURN elementId(n) AS id, labels(n) AS labels, properties(n) AS p", s=src).data()
        if not nodes:
            raise ValueError("sample work not found")
        groups, new_id = {}, {}
        for n in nodes:
            groups.setdefault(tuple(sorted(n["labels"])), []).append({"id": n["id"], "p": {**n["p"], "work_id": w}})
        for labels, rows in groups.items():
            lab = ":".join(f"`{l}`" for l in labels)
            for r in tx.run(f"UNWIND $rows AS r CREATE (n:{lab}) SET n = r.p RETURN r.id AS old, elementId(n) AS new", rows=rows):
                new_id[r["old"]] = r["new"]
        rels = tx.run("MATCH (a {work_id:$s})-[r]->(b {work_id:$s}) RETURN elementId(a) AS a, elementId(b) AS b, type(r) AS t, properties(r) AS p", s=src).data()
        by_type = {}
        for r in rels:
            by_type.setdefault(r["t"], []).append({"a": new_id[r["a"]], "b": new_id[r["b"]], "p": r["p"]})
        for t, rows in by_type.items():
            tx.run(f"UNWIND $rows AS r MATCH (a) WHERE elementId(a) = r.a MATCH (b) WHERE elementId(b) = r.b CREATE (a)-[x:`{t}`]->(b) SET x = r.p", rows=rows)
        return tx.run("MATCH (n:Work {work_id:$w}) RETURN n.title AS title, n.target_eps AS target_eps", w=w).single().data()

    return {"work_id": w, **_write(tx_fn)}


def get_work(w: str) -> dict:
    def tx_fn(tx):
        work = _require_work(tx, w)
        chars = tx.run(
            "MATCH (c:Character {work_id:$w}) RETURN c.name AS name, c.tier AS tier ORDER BY c.id", w=w
        ).data()
        return {**work, "last_ep": _last_ep(tx, w), "characters": chars}

    return _read(tx_fn)


# ---------- Characters ----------
JSON_FIELDS = ("personality", "arc", "backstory", "never")


def upsert_character(w: str, name: str, fields: dict, aliases: list[str], origin: str) -> dict:
    def tx_fn(tx):
        _require_work(tx, w)
        cid = _names(tx, w)["Character"].get(name)
        created = cid is None
        if created:
            cid = f"c{_next_seq(tx, w, 'c')}"
            tx.run(
                "MATCH (w:Work {work_id:$w}) CREATE (w)-[:HAS_CHARACTER]->"
                "(:Character {work_id:$w, id:$id, name:$name, tier:'support', origin:'{}'})",
                w=w, id=cid, name=name,
            )
        props = {k: (json.dumps(v, ensure_ascii=False) if k in JSON_FIELDS else v) for k, v in fields.items()}
        rec = tx.run("MATCH (c:Character {work_id:$w, id:$id}) RETURN c.origin AS o, c.tier AS t", w=w, id=cid).single()
        old, old_tier = rec["o"], rec["t"]
        org = json.loads(old or "{}") | {k: origin for k in fields}
        tx.run(
            "MATCH (c:Character {work_id:$w, id:$id}) SET c += $p, c.origin = $o",
            w=w, id=cid, p=props, o=json.dumps(org),
        )
        if created or ("tier" in fields and fields["tier"] != old_tier):
            set_role(tx, w, cid, fields.get("tier", "support"), _last_ep(tx, w))
        for a in aliases:
            tx.run(
                "MATCH (c:Character {work_id:$w, id:$id}) MERGE (a:Alias {work_id:$w, name:$a}) "
                "MERGE (c)-[:ALSO_KNOWN_AS]->(a)", w=w, id=cid, a=a,
            )
        return {"id": cid, "name": name, "created": created}

    return _write(tx_fn)


def _char_props(node) -> dict:
    d = dict(node)
    for k in JSON_FIELDS + ("origin",):
        if isinstance(d.get(k), str):
            d[k] = json.loads(d[k])
    return d


def get_character(w: str, name: str, ep: int | None = None) -> dict:
    """If ep is given, also returns the state as of the end of that episode (growth record, location, alive or dead)."""

    def tx_fn(tx):
        work = _require_work(tx, w)
        cid = _names(tx, w)["Character"].get(name)
        if cid is None:
            raise Rejected("no_character", name=name)
        n = ep if ep is not None else _last_ep(tx, w)
        c = tx.run(
            "MATCH (c:Character {work_id:$w, id:$id}) OPTIONAL MATCH (c)-[:ALSO_KNOWN_AS]->(a) "
            "RETURN c, collect(a.name) AS aliases", w=w, id=cid,
        ).single()
        facets = tx.run(
            "MATCH (:Character {work_id:$w, id:$id})-[:HAS_FACET]->(f:Facet) WHERE f.ep <= $ep "
            "OPTIONAL MATCH (f)-[:CAUSED_BY]->(ev:Event) "
            "RETURN f.ep AS ep, f.type AS type, f.text AS text, ev.summary AS cause ORDER BY f.ep, f.id",
            w=w, id=cid, ep=n,
        ).data()
        loc = tx.run(
            f"MATCH (:Character {{work_id:$w, id:$id}})-[r:LOCATED]->(l) WHERE {_at('r')} RETURN l.name AS n",
            w=w, id=cid, ep=n,
        ).single()
        st = tx.run(
            f"MATCH (:Character {{work_id:$w, id:$id}})-[r:STATUS]->() WHERE {_at('r')} RETURN r.state AS s",
            w=w, id=cid, ep=n,
        ).single()
        role = tx.run(
            f"MATCH (:Character {{work_id:$w, id:$id}})-[r:ROLE]->() WHERE {_at('r')} RETURN r.state AS s",
            w=w, id=cid, ep=n,
        ).single()
        portrait = tx.run(
            "MATCH (:Character {work_id:$w, id:$id})-[:HAS_PORTRAIT]->(p:Portrait) "
            "WHERE p.ep <= $ep AND coalesce(p.review, '') <> 'rejected' "
            "RETURN p.ep AS ep, p.text AS text ORDER BY p.ep DESC LIMIT 1",
            w=w, id=cid, ep=n,
        ).single()
        return {
            **_char_props(c["c"]), **({"tier": role["s"]} if role else {}), "aliases": c["aliases"], "ep": n, "facets": facets,
            "portrait": dict(portrait) if portrait else None,
            "location": loc["n"] if loc else None, "status": st["s"] if st else "active",
            "work_title": work["title"],
        }

    return _read(tx_fn)


# ---------- Point-in-time queries ----------
def relations_at(w: str, ep: int, only: list[str] | None = None) -> list[dict]:
    def tx_fn(tx):
        _require_work(tx, w)
        return tx.run(
            f"MATCH (a:Character {{work_id:$w}})-[r:RELATES]->(b:Character) WHERE {_at('r')} "
            "AND ($only IS NULL OR (a.id IN $only AND b.id IN $only)) "
            "WITH a, b, r ORDER BY a.id, b.id "
            "RETURN a.name AS a, b.name AS b, r.state AS state, r.from_ep AS since",
            w=w, ep=ep, only=only,
        ).data()

    return _read(tx_fn)


def items_at(w: str, ep: int, only: list[str] | None = None) -> list[dict]:
    def tx_fn(tx):
        _require_work(tx, w)
        return tx.run(
            "MATCH (i:Item {work_id:$w}) "
            f"OPTIONAL MATCH (c:Character)-[r:OWNS]->(i) WHERE {_at('r')} "
            "WITH i, c, r WHERE $only IS NULL OR c.id IN $only "
            "RETURN i.name AS item, c.name AS owner, r.from_ep AS since ORDER BY i.id",
            w=w, ep=ep, only=only,
        ).data()

    return _read(tx_fn)


# ---------- Queries for the web UI ----------
def list_episodes(w: str) -> list[dict]:
    def tx_fn(tx):
        _require_work(tx, w)
        return tx.run(
            "MATCH (e:Episode {work_id:$w}) RETURN e.no AS ep, e.summary AS summary ORDER BY e.no", w=w
        ).data()

    return _read(tx_fn)


def get_episode(w: str, ep: int) -> dict:
    def tx_fn(tx):
        _require_work(tx, w)
        rec = tx.run(
            "MATCH (e:Episode {work_id:$w, no:$ep}) RETURN e.no AS ep, e.text AS text, e.summary AS summary",
            w=w, ep=ep,
        ).single()
        if rec is None:
            raise Rejected("no_episode", ep=ep)
        return dict(rec)

    return _read(tx_fn)


def graph_at(w: str, ep: int) -> dict:
    """Characters and relations as of the end of episode ep. Characters the author rejected are left out."""

    def tx_fn(tx):
        _require_work(tx, w)
        nodes = tx.run(
            "MATCH (c:Character {work_id:$w}) WHERE coalesce(c.first_ep, 0) <= $ep "
            "AND coalesce(c.review, '') <> 'rejected' " + ROLE_AT +
            "RETURN c.id AS key, c.name AS name, coalesce(ro.state, c.tier) AS tier, "
            "coalesce(st.state, 'active') AS status ORDER BY c.id",
            w=w, ep=ep,
        ).data()
        edges = tx.run(
            f"MATCH (a:Character {{work_id:$w}})-[r:RELATES]->(b:Character) WHERE {_at('r')} "
            "RETURN a.id AS `from`, b.id AS `to`, r.state AS label",
            w=w, ep=ep,
        ).data()
        keys = {n["key"] for n in nodes}
        return {"nodes": nodes, "edges": [e for e in edges if e["from"] in keys and e["to"] in keys]}

    return _read(tx_fn)


def review(w: str, key: str, approve: bool) -> dict:
    """Record the author's approval or rejection of AI-created characters and portraits."""

    def tx_fn(tx):
        _require_work(tx, w)
        rec = tx.run(
            "MATCH (n {work_id:$w, id:$k}) WHERE n:Character OR n:Portrait "
            "SET n.review = $r, n.reviewed_by = 'author' "
            "WITH n OPTIONAL MATCH (c:Character)-[:HAS_PORTRAIT]->(n) "
            "RETURN labels(n)[0] AS kind, coalesce(n.name, c.name) AS name",
            w=w, k=key, r="approved" if approve else "rejected",
        ).single()
        if rec is None:
            raise Rejected("no_pending")
        return {**dict(rec), "approve": approve}

    return _write(tx_fn)


# ---------- Context ----------
def context_data(w: str, ep: int, names: list[str] | None) -> dict:
    """Material for writing episode ep. State is as of the end of episode ep-1."""

    def tx_fn(tx):
        work = _require_work(tx, w)
        if ep > 1 and tx.run("MATCH (e:Episode {work_id:$w, no:$n}) RETURN e", w=w, n=ep - 1).single() is None:
            raise Rejected("prev_missing", missing=_last_ep(tx, w) + 1)
        n = ep - 1
        recent = tx.run(
            "MATCH (e:Episode {work_id:$w}) WHERE e.no >= $lo AND e.no <= $hi "
            "RETURN e.no AS no, e.summary AS summary ORDER BY e.no",
            w=w, lo=ep - 3, hi=n,
        ).data()
        m = _names(tx, w)
        if names:
            ids = [m["Character"][x] for x in names if x in m["Character"]]
            unknown = [x for x in names if x not in m["Character"]]
        else:
            # Main characters at that point who have not exited or died. Departed main characters can still be looked up via state
            mains = [r["id"] for r in tx.run(
                "MATCH (c:Character {work_id:$w}) " + ROLE_AT +
                "WITH c, coalesce(ro.state, c.tier) AS tier, coalesce(st.state, 'active') AS status "
                "WHERE tier = 'main' AND status = 'active' RETURN c.id AS id ORDER BY c.id", w=w, ep=n)]
            prev = [r["id"] for r in tx.run(
                "MATCH (c:Character)-[:APPEARS_IN]->(:Episode {work_id:$w, no:$n}) RETURN c.id AS id", w=w, n=n
            )] if n else []
            ids = mains + [i for i in prev if i not in mains]
            unknown = []
        return {"work": work, "ep": ep, "recent": recent, "ids": ids, "unknown": unknown,
                "id_names": [m["chars"][i]["name"] for i in ids]}

    base = _read(tx_fn)
    n = ep - 1
    chars = []
    for name in base.pop("id_names"):
        c = get_character(w, name, n)
        # Leave out facets already folded into the portrait; include only facets created after it
        since = c["portrait"]["ep"] if c["portrait"] else 0
        c["facets"] = [f for f in c["facets"] if f["ep"] > since]
        chars.append(c)
    return {
        **base, "characters": chars,
        "relations": relations_at(w, n, base["ids"]),
        "items": [i for i in items_at(w, n, base["ids"]) if i["owner"]],
    }


def departed(w: str, ep: int) -> list[dict]:
    """Characters dead or out of the story at the end of episode ep-1, with aliases, for the draft check."""
    def fn(tx):
        _require_work(tx, w)
        chars = _names(tx, w)["chars"]
        return [{"name": r["name"], "state": r["state"], "aliases": chars[r["id"]]["aliases"]} for r in tx.run(
            "MATCH (c:Character {work_id:$w})-[r:STATUS]->() "
            "WHERE r.from_ep <= $p AND (r.to_ep IS NULL OR r.to_ep > $p) AND r.state IN ['dead', 'exited'] "
            "RETURN c.id AS id, c.name AS name, r.state AS state", w=w, p=ep - 1)]
    return _read(fn)


# ---------- Episode commits ----------
PORTRAIT_DUE = 5  # shortcut: arbitrary threshold with no basis; prompts a re-summary once this many new facets pile up after a portrait, upgrade when real usage shows a better number


def commit_episode(w: str, ep: int, text: str, ex: Extraction) -> dict:
    return _write(_commit_tx, w, ep, text, ex)


def _commit_tx(tx, w: str, ep: int, text: str, ex: Extraction) -> dict:
    _require_work(tx, w)
    if tx.run("MATCH (e:Episode {work_id:$w, no:$ep}) RETURN e", w=w, ep=ep).single():
        return {"already": True, "ep": ep}
    last = _last_ep(tx, w)
    if ep != last + 1:
        raise Rejected("ep_gap", expected=last + 1, got=ep)

    out = {k: [] for k in (
        "new_characters", "merged", "new_items", "new_locations", "relations", "item_moves",
        "moves", "statuses", "roles", "facets", "events", "promoted", "missing", "gone_appears", "rejected",
    )}
    out["ep"] = ep
    m = _names(tx, w)
    eid = f"ep{ep}"
    tx.run(
        "MATCH (w:Work {work_id:$w}) CREATE (w)-[:HAS_EPISODE]->(:Episode {work_id:$w, id:$id, no:$ep, "
        "summary:$s, text:$t, author:$a, picked_by:$p, revision:1})",
        w=w, id=eid, ep=ep, s=ex.summary, t=text, a=ex.author, p=ex.picked_by,
    )
    if last:
        tx.run(
            "MATCH (a:Episode {work_id:$w, no:$p}), (b:Episode {work_id:$w, no:$n}) CREATE (a)-[:NEXT]->(b)",
            w=w, p=last, n=ep,
        )

    pending = []  # (kind, subject_id, object_id, from_id, value, trigger_key)

    def reject(what: str, name: str, reason: str):
        out["rejected"].append({"what": what, "name": name, "reason": reason})

    # New entries
    for ne in ex.new_entities:
        if ne.name in m[ne.type]:
            out["merged"].append({"type": ne.type, "name": ne.name})
            continue
        if ne.type == "Character":
            nid = f"c{_next_seq(tx, w, 'c')}"
            tx.run(
                "MATCH (w:Work {work_id:$w}) CREATE (w)-[:HAS_CHARACTER]->(:Character {work_id:$w, id:$id, "
                "name:$n, tier:'extra', note:$note, first_ep:$ep, origin:$o})",
                w=w, id=nid, n=ne.name, note=ne.note, ep=ep, o=json.dumps({"name": "ai"}),
            )
            m["chars"][nid] = {"id": nid, "name": ne.name, "tier": "extra", "aliases": []}
            pending.append(("role", nid, nid, None, "extra", None))  # record the first role too, so point-in-time lookups are correct
            out["new_characters"].append({"id": nid, "name": ne.name, "note": ne.note})
        else:
            prefix = "i" if ne.type == "Item" else "l"
            nid = f"{prefix}{_next_seq(tx, w, prefix)}"
            tx.run(
                f"MATCH (w:Work {{work_id:$w}}) CREATE (w)-[:HAS_{ne.type.upper()}]->"
                f"(:{ne.type} {{work_id:$w, id:$id, name:$n, note:$note, first_ep:$ep}})",
                w=w, id=nid, n=ne.name, note=ne.note, ep=ep,
            )
            out["new_items" if ne.type == "Item" else "new_locations"].append({"id": nid, "name": ne.name})
        m[ne.type][ne.name] = nid
    for ne in ex.new_entities:
        if ne.type == "Item" and ne.owner and ne.name not in [x["name"] for x in out["merged"]]:
            if ne.owner in m["Character"]:
                pending.append(("item_move", m["Character"][ne.owner], m["Item"][ne.name], None, None, None))
            else:
                reject("item owner", ne.owner, "unknown")

    # Characters present
    present = []
    for name in ex.characters_present:
        cid = m["Character"].get(name)
        if cid is None:
            reject("character present", name, "unknown")
            continue
        present.append(cid)
        tx.run(
            "MATCH (c:Character {work_id:$w, id:$c}), (e:Episode {work_id:$w, no:$ep}) MERGE (c)-[:APPEARS_IN]->(e)",
            w=w, c=cid, ep=ep,
        )

    # Events
    keymap = {}
    for i, ev in enumerate(ex.events, 1):
        evid = f"e{ep}_{i}"
        keymap[ev.key] = evid
        tx.run(
            "MATCH (e:Episode {work_id:$w, no:$ep}) CREATE (v:Event {work_id:$w, id:$id, ep:$ep, summary:$s, type:$t}) "
            "CREATE (v)-[:IN_EPISODE]->(e)",
            w=w, ep=ep, id=evid, s=ev.summary, t=ev.type,
        )
        out["events"].append({"id": evid, "summary": ev.summary})
        for p in ev.participants:
            if p in m["Character"]:
                tx.run(
                    "MATCH (c:Character {work_id:$w, id:$c}), (v:Event {work_id:$w, id:$v}) MERGE (c)-[:PARTICIPATES]->(v)",
                    w=w, c=m["Character"][p], v=evid,
                )
            else:
                reject("event participant", p, "unknown")
    for ev in ex.events:
        for cause in ev.causes:
            src = keymap.get(cause, cause)
            ok = tx.run(
                "MATCH (a:Event {work_id:$w, id:$a}), (b:Event {work_id:$w, id:$b}) MERGE (a)-[:CAUSES]->(b) RETURN a",
                w=w, a=src, b=keymap[ev.key],
            ).single()
            if ok is None:
                reject("event cause", cause, "unknown_event")

    # Changes
    def cid_of(name):
        return m["Character"].get(name)

    for ch in ex.changes:
        if ch.trigger and ch.trigger not in keymap:
            reject("change cause", ch.trigger, "unknown_event")
            continue
        if ch.kind == "relation":
            s, o = cid_of(ch.subject), cid_of(ch.object)
            if not (s and o):
                reject("relationship change", ch.subject if not s else ch.object, "unknown")
                continue
            pending.append(("relation", s, o, None, ch.value, ch.trigger))
        elif ch.kind == "item_move":
            item, to = m["Item"].get(ch.item), cid_of(ch.to)
            if not (item and to):
                reject("item handover", ch.item if not item else ch.to, "unknown")
                continue
            pending.append(("item_move", to, item, ch.from_, None, ch.trigger))
        elif ch.kind == "move":
            s, loc = cid_of(ch.subject), m["Location"].get(ch.to)
            if not (s and loc):
                reject("move", ch.subject if not s else ch.to, "unknown")
                continue
            pending.append(("move", s, loc, None, None, ch.trigger))
        elif ch.kind == "status":
            s = cid_of(ch.subject)
            if not s:
                reject("status change", ch.subject, "unknown")
                continue
            pending.append(("status", s, eid, None, ch.value, ch.trigger))
        elif ch.kind == "role":
            s = cid_of(ch.subject)
            if not s:
                reject("role change", ch.subject, "unknown")
                continue
            pending.append(("role", s, s, None, ch.value, ch.trigger))

    for seq, (kind, s, o, frm, value, trig) in enumerate(pending, 1):
        from_id = None
        if kind == "item_move":
            cur = tx.run(
                "MATCH (c:Character)-[r:OWNS]->(:Item {work_id:$w, id:$i}) WHERE r.to_ep IS NULL RETURN c.id AS id, c.name AS name",
                w=w, i=o,
            ).single()
            from_id = cur["id"] if cur else None
            if frm is not None and (cur is None or cid_of(frm) != cur["id"]):
                reject("item handover", frm, "not_owner")
                continue
            if from_id == s:  # a move to someone who already holds it is not a change
                continue
        old_tier = m["chars"][s]["tier"] if kind == "role" else None
        c = {"id": f"ch{ep}_{seq}", "kind": kind, "subject_id": s, "object_id": o, "from_id": from_id,
             "value": value, "ep": ep, "seq": seq}
        record_change(tx, w, c, key=f"{w}:{ep}:{seq}", trigger=keymap[trig] if trig else None)
        names = {i: d["name"] for i, d in m["chars"].items()}
        if kind == "relation":
            out["relations"].append({"a": names[s], "b": names[o], "state": value})
        elif kind == "item_move":
            item_name = next(k for k, v in m["Item"].items() if v == o)
            out["item_moves"].append({"item": item_name, "from": names.get(from_id), "to": names[s]})
        elif kind == "move":
            out["moves"].append({"who": names[s], "to": next(k for k, v in m["Location"].items() if v == o)})
        elif kind == "status":
            out["statuses"].append({"who": names[s], "state": value})
        elif old_tier and old_tier != value and not any(n["id"] == s for n in out["new_characters"]):
            out["roles"].append({"who": names[s], "from": old_tier, "to": value})
            m["chars"][s]["tier"] = value

    # Growth record
    for i, f in enumerate(ex.facets, 1):
        cid = cid_of(f.char)
        if not cid:
            reject("character trait", f.char, "unknown")
            continue
        if f.trigger and f.trigger not in keymap:
            reject("trait cause", f.trigger, "unknown_event")
            continue
        fid = f"f{ep}_{i}"
        tx.run(
            "MATCH (c:Character {work_id:$w, id:$c}) "
            "CREATE (c)-[:HAS_FACET]->(:Facet {work_id:$w, id:$id, ep:$ep, type:$t, text:$x})",
            w=w, c=cid, id=fid, ep=ep, t=f.type, x=f.text,
        )
        if f.trigger:
            tx.run(
                "MATCH (f:Facet {work_id:$w, id:$f}), (v:Event {work_id:$w, id:$v}) MERGE (f)-[:CAUSED_BY]->(v)",
                w=w, f=fid, v=keymap[f.trigger],
            )
        out["facets"].append({"who": m["chars"][cid]["name"], "type": f.type, "text": f.text})

    # Portrait rewrite: a description re-written by folding in the facets so far. Old portraits are kept, not deleted
    out["portraits"] = []
    for p in ex.portraits:
        cid = cid_of(p.char)
        if not cid:
            reject("portrait", p.char, "unknown")
            continue
        pid = f"p{ep}_{cid}"
        tx.run(
            "MATCH (c:Character {work_id:$w, id:$c}) "
            "CREATE (c)-[:HAS_PORTRAIT]->(:Portrait {work_id:$w, id:$id, ep:$ep, text:$t, origin:'ai'})",
            w=w, c=cid, id=pid, ep=ep, t=p.text,
        )
        out["portraits"].append({"id": pid, "who": m["chars"][cid]["name"]})

    # If many facets have piled up since the last portrait rewrite, prompt for another
    out["portrait_due"] = tx.run(
        "MATCH (c:Character {work_id:$w}) WHERE c.id IN $present "
        "OPTIONAL MATCH (c)-[:HAS_PORTRAIT]->(p:Portrait) WHERE coalesce(p.review, '') <> 'rejected' "
        "WITH c, coalesce(max(p.ep), 0) AS since "
        "MATCH (c)-[:HAS_FACET]->(f:Facet) WHERE f.ep > since "
        "WITH c, count(f) AS n WHERE n >= $limit RETURN c.name AS name, n",
        w=w, present=present, limit=PORTRAIT_DUE,
    ).data()

    # Auto-promotion: an extra who appears in 2 or more episodes, or has an open relation with a main character, becomes support
    promo = tx.run(
        "MATCH (c:Character {work_id:$w, tier:'extra'}) WHERE c.id IN $present "
        "OPTIONAL MATCH (c)-[:APPEARS_IN]->(e:Episode) WITH c, count(DISTINCT e) AS eps "
        "OPTIONAL MATCH (c)-[r:RELATES]-(:Character {tier:'main'}) WHERE r.to_ep IS NULL "
        "WITH c, eps, count(r) AS rels WHERE eps >= 2 OR rels > 0 "
        "RETURN c.id AS id, c.name AS name, eps >= 2 AS reappeared",
        w=w, present=present,
    ).data()
    for i, p in enumerate(promo, len(pending) + 1):
        c = {"id": f"ch{ep}_{i}", "kind": "role", "subject_id": p["id"], "object_id": p["id"], "from_id": None,
             "value": "support", "ep": ep, "seq": i}
        record_change(tx, w, c, key=f"{w}:{ep}:{i}")
    out["promoted"] = [{"name": p["name"], "reappeared": p["reappeared"]} for p in promo]

    # Missing-character alert: a name or alias (2+ characters) appears in the text but is not in the characters present
    m2 = _names(tx, w)
    # characters only talked about or remembered: the extractor already accounted for them, so no alerts
    mentioned = {m2["Character"][n] for n in ex.characters_mentioned if n in m2["Character"]}
    for cid, c in m2["chars"].items():
        if cid in present or cid in mentioned:
            continue
        hit = [n for n in [c["name"], *c["aliases"]] if len(n) >= 2 and _mentions(n, text)]
        if hit:
            out["missing"].append({"name": c["name"], "seen_as": hit[0]})

    # An exited or dead character appears without a return record (state as of the previous episode)
    revived = {s for (k, s, _, _, v, _) in pending if k == "status" and v == "active"}
    for row in tx.run(
        "MATCH (c:Character {work_id:$w})-[r:STATUS]->() "
        "WHERE r.from_ep <= $p AND (r.to_ep IS NULL OR r.to_ep > $p) AND r.state IN ['dead', 'exited'] "
        "RETURN c.id AS id, c.name AS name, r.state AS state",
        w=w, p=ep - 1,
    ):
        if row["id"] not in revived and (row["id"] in present or (row["id"] not in mentioned and _mentions(row["name"], text))):
            out["gone_appears"].append({"name": row["name"], "state": row["state"]})
    return out
