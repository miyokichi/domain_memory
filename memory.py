"""Local decision memory. All operations use a single trusted workspace."""
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
import json
import re
import sqlite3


def dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(d, names):
    for k in names.split():
        require(isinstance(d.get(k), str) and d[k].strip(), "Missing string: " + k)


def iso(s):
    require(isinstance(s, str) and date.fromisoformat(s).isoformat() == s, "Use YYYY-MM-DD")
    return s


def number(x, unit="nm"):
    require(unit in ("nm", "µm", "μm", "um"), "unit")
    require(re.fullmatch(r"[0-9]{1,14}(?:[.][0-9]{1,10})?", str(x)), "decimal value")
    return Decimal(str(x)) * (1 if unit == "nm" else 1000)


SCOPE = "product stage item line"
KEY = SCOPE + " report layout header"
EMPTY = {"bindings": [], "rules": []}


def match(row, query, keys):
    return all(row[k] == query.get(k) for k in keys.split())


def apply(model, patch):
    """Only explicit, evidence-linked edits. Scope of a correction is exact."""
    m = json.loads(dump(model))
    p = dict(patch)
    fields(p, "kind source revision location finding_id " + SCOPE)
    kind = p.pop("kind")
    if kind == "binding":
        fields(p, KEY + " role")
        require(p["role"] in ("measured", "design", "target", "limit"), "invalid role")
        group, key = "bindings", KEY
    elif kind == "rule":
        fields(p, "start")
        iso(p["start"])
        require(number(p["min_nm"]) > 0, "nonpositive threshold")
        group, key = "rules", SCOPE + " start"
    else:
        raise ValueError("kind must be rule or binding")
    allowed = set((key + " source revision location finding_id").split())
    allowed.add("role" if kind == "binding" else "min_nm")
    require(set(p) == allowed, "unexpected or missing field " + str(set(p) ^ allowed))
    m[group] = [r for r in m[group] if not match(r, p, key)] + [p]
    return m


def resolve(model, q):
    fields(q, SCOPE + " date report layout")
    day = iso(q["date"])
    rules = [r for r in model["rules"] if match(r, q, SCOPE) and r["start"] <= day]
    rule = max(rules, key=lambda r: r["start"], default=None)
    bindings = [b for b in model["bindings"] if match(b, q, SCOPE + " report layout")]
    return {"rule": rule, "bindings": bindings}


def decide(model, q):
    """One measurement per check. Missing or ambiguous evidence stays unknown."""
    out = {"result": "UNKNOWN"}
    try:
        missing = [k for k in (SCOPE + " date report layout").split() if not q.get(k)]
        if missing:
            return dict(out, reason="missing_scope", missing=missing)
        ctx = resolve(model, q)
        if not ctx["rule"]:
            return dict(out, reason="no_rule")
        out["rule"] = ctx["rule"]
        known = {b["header"]: b for b in ctx["bindings"]}
        candidates = []
        for c in q.get("cells", []):
            fields(c, "header")
            b = known.get(c["header"])
            if b and b["role"] == "measured":
                candidates.append((b, c))
        if not candidates:
            return dict(out, reason="missing_measurement",
                        expected=[h for h, b in known.items() if b["role"] == "measured"])
        if len(candidates) != 1:
            return dict(out, reason="ambiguous_measurement")
        b, c = candidates[0]
        fields(c, "source revision location unit")
        out.update(binding=b, cell=c)
        v = number(c["value"], c["unit"])
        limit = number(out["rule"]["min_nm"])
        return dict(out, result="OK" if v >= limit else "NG",
                    nm=format(v, "f"), margin_nm=format(v-limit, "f"))
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        return dict(out, reason="invalid_input", detail=str(e))


def validate_finding(s, f):
    require(s["version"] == 1, "unsupported work-review version")
    require(f["id"].startswith(s["review_id"] + ":"), "finding ID mismatch")
    require(f["status"] == "ready" and f["kind"] != "question", "not ready")
    events = {e["id"]: e for e in s["log"]}
    ok = False
    for cite in f["evidence"]:
        e = events[cite["log_id"]]
        require(cite["quote"].strip() and cite["quote"] in e["text"], "invalid quote")
        valid = e["role"] == "user" or (e["role"] == "tool" and e.get("succeeded") is True)
        ok |= valid and e["sequence"] >= s["new_from"]
    require(ok, "no new user/tool evidence")
    return f


def compare(old, new, suite):
    rows = []
    for test in suite:
        q, expect = test["query"], test["expect"]
        require(expect["result"] in ("OK", "NG", "UNKNOWN"), "bad test")
        if expect["result"] != "UNKNOWN":
            require("rule.revision" in expect and "cell.location" in expect, "test needs provenance")
        else:
            require("reason" in expect, "test needs hold reason")
        def passes(a):
            for key, target in expect.items():
                obj = a
                for part in key.split("."):
                    if not isinstance(obj, dict) or part not in obj:
                        return False
                    obj = obj[part]
                if obj != target:
                    return False
            return True
        a, b = decide(old, q), decide(new, q)
        rows.append(dict(name=test["name"], before=a["result"], after=b["result"],
                         was_correct=passes(a), correct=passes(b), expect=expect, actual=b))
    return dict(tests=rows, gains=sum(r["correct"] and not r["was_correct"] for r in rows),
                regressions=sum(r["was_correct"] and not r["correct"] for r in rows),
                passed=bool(rows) and all(r["correct"] for r in rows))


class Memory:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=8)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS evidence(id TEXT PRIMARY KEY, finding TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS versions(
          id INTEGER PRIMARY KEY, model TEXT NOT NULL, actor TEXT, cause TEXT,
          created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS drafts(
          id INTEGER PRIMARY KEY, parent INTEGER, edit TEXT, state TEXT, report TEXT,
          created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS decisions(
          id INTEGER PRIMARY KEY, version INTEGER, request TEXT, response TEXT,
          created TEXT DEFAULT CURRENT_TIMESTAMP);
        """)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO versions(id,model) VALUES(0,?)", (dump(EMPTY),))

    def close(self):
        self.db.close()

    def version(self, n=None):
        if n is None:
            r = self.db.execute("SELECT * FROM versions ORDER BY id DESC LIMIT 1").fetchone()
        else:
            r = self.db.execute("SELECT * FROM versions WHERE id=?", (n,)).fetchone()
        require(r is not None, "unknown version")
        return r["id"], json.loads(r["model"])

    def import_review(self, snapshot):
        accepted, held = [], []
        with self.db:
            for f in snapshot["findings"]:
                if f["status"] != "ready":
                    held.append(f["id"])
                    continue
                data = dump(validate_finding(snapshot, f))
                self.db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)", (f["id"], data))
                require(self.finding(f["id"]) == f, "ID collision")
                accepted.append(f["id"])
        return dict(ready=accepted, held=held)

    def import_db(self, path, review_id):
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as src:
            row = src.execute("SELECT snapshot FROM reviews WHERE id=?", (review_id,)).fetchone()
            require(row, "unknown review")
            s = json.loads(row[0])
            require(s["review_id"] == review_id, "unexpected review")
            return self.import_review(s)

    def finding(self, fid):
        r = self.db.execute("SELECT finding FROM evidence WHERE id=?", (fid,)).fetchone()
        require(r, "unknown evidence")
        return json.loads(r[0])

    def propose(self, edit):
        f = self.finding(edit["finding_id"])
        require(any(match(doc, edit, "source revision location") for doc in f["documents"]),
                "document, revision and location must match one cited reference")
        v, m = self.version()
        candidate = apply(m, edit)
        require(any(r not in m[k] for k in EMPTY for r in candidate[k]), "unchanged")
        with self.db:
            cur = self.db.execute("INSERT INTO drafts(parent,edit,state) VALUES(?,?,'pending')",
                                  (v, dump(edit)))
        return dict(draft=cur.lastrowid, parent=v, state="pending")

    def draft(self, n):
        r = self.db.execute("SELECT * FROM drafts WHERE id=?", (n,)).fetchone()
        require(r and r["state"] == "pending", "draft unavailable")
        v, m = self.version()
        require(v == r["parent"], "stale draft, re-propose against latest version")
        p = json.loads(r["edit"])
        return m, apply(m, p), p

    def evaluate(self, n, suite):
        old, new, p = self.draft(n)
        report = compare(old, new, suite)
        target = {k: v for k, v in p.items() if k != "kind"}
        targeted = any(r["actual"].get(p["kind"]) == target for r in report["tests"])
        # Non-measurement mappings only exclude fields; explicitly test for that case.
        if p.get("role") in ("design", "target", "limit"):
            targeted = any(match(t["query"], p, SCOPE + " report layout")
                           and any(c["header"] == p["header"] for c in t["query"]["cells"])
                           and t["expect"].get("reason") == "missing_measurement" for t in suite)
        # Previously approved test inputs must remain covered. A revised rule can
        # change an expected value, but the reviewer sees the changed expectations.
        last = self.db.execute(
            "SELECT report FROM drafts WHERE state='published' ORDER BY parent DESC LIMIT 1"
        ).fetchone()
        previous = json.loads(last[0])["suite"] if last else []
        inputs = {dump(t["query"]): t["expect"] for t in suite}
        report["omitted"] = [t["name"] for t in previous if dump(t["query"]) not in inputs]
        changes = [t for t in previous if dump(t["query"]) in inputs and
                   inputs[dump(t["query"])] != t["expect"]]
        report["changed_expectations"] = [dict(name=t["name"], old=t["expect"],
                                                new=inputs[dump(t["query"])]) for t in changes]
        report["targeted"] = targeted
        report["passed"] &= (targeted and not report["omitted"] and len(inputs) == len(suite)
                             and all(match(t["query"], p, SCOPE) and p["kind"] == "rule"
                                     and t["query"]["date"] >= p["start"] for t in changes))
        return dict(report, edit=p, evidence=self.finding(p["finding_id"]))

    def reject(self, n, reason):
        require(reason.strip(), "record a reason")
        with self.db:
            cur = self.db.execute("UPDATE drafts SET state='rejected',report=? "
                                  "WHERE id=? AND state='pending'", (dump({"reason":reason}), n))
            require(cur.rowcount == 1, "draft unavailable")
        return dict(draft=n, state="rejected")

    def approve(self, n, suite, actor):
        require(actor.strip(), "reviewer required")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            report = self.evaluate(n, suite)
            require(report["passed"], "test failure or no coverage for edit")
            _, new, _ = self.draft(n)
            cur = self.db.execute("INSERT INTO versions(model,actor,cause) VALUES(?,?,?)",
                                  (dump(new), actor, f"draft {n}"))
            self.db.execute("UPDATE drafts SET state='published',report=? WHERE id=?",
                            (dump(dict(report, suite=suite)), n))
            return dict(version=cur.lastrowid, gains=report["gains"], regressions=report["regressions"])

    def check(self, q):
        v, m = self.version()
        answer = dict(decide(m, q), version=v)
        with self.db:
            cur = self.db.execute("INSERT INTO decisions(version,request,response) VALUES(?,?,?)",
                                  (v, dump(q), dump(answer)))
        return dict(answer, decision_id=cur.lastrowid)

    def impact(self):
        v, m = self.version()
        for r in self.db.execute("SELECT * FROM decisions WHERE version < ?", (v,)):
            a = json.loads(r["response"])
            a.pop("version")
            b = decide(m, json.loads(r["request"]))
            if a != b:
                yield dict(decision_id=r["id"], old_version=r["version"], version=v, before=a, after=b)
