"""Local decision memory. All operations use a single trusted workspace."""
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
import hashlib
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


def header_issue(header):
    parts = [part.strip().casefold() for part in header.split("/")]
    if parts[-1] == "cd" and not any(parts[:-1]):
        return "missing_parent"
    for part in parts:
        if part in ("設計", "設計値", "design", "design value"):
            return "design"
        if part in ("目標", "目標値", "target"):
            return "target"
        if part in ("下限", "規定下限", "limit"):
            return "limit"
    return None


def apply(model, patch):
    """Only explicit, evidence-linked edits. Scope of a correction is exact."""
    m = json.loads(dump(model))
    p = dict(patch)
    fields(p, "kind source revision location finding_id " + SCOPE)
    kind = p.pop("kind")
    if kind == "binding":
        fields(p, KEY + " role")
        require(p["role"] in ("measured", "design", "target", "limit"), "invalid role")
        if p["role"] == "measured":
            issue = header_issue(p["header"])
            require(not issue, issue)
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


def input_diagnosis(cells):
    if not cells:
        return "missing_input"
    if len(cells) > 1:
        return "ambiguous_input"
    cell = cells[0]
    if cell.get("value") is None or not str(cell["value"]).strip():
        return "missing_input"
    try:
        fields(cell, "source revision location unit")
        number(cell["value"], cell["unit"])
    except (ValueError, KeyError, TypeError):
        return "invalid_input"
    return "unmapped_header"


def decide(model, q, *, confirmed_header=None, trace=None):
    """One measurement per check. Missing or ambiguous evidence stays unknown."""
    out = {"result": "UNKNOWN"}
    try:
        missing = [k for k in (SCOPE + " date report layout").split() if not q.get(k)]
        if missing:
            return dict(out, reason="missing_scope", diagnosis="missing_scope", missing=missing)
        ctx = resolve(model, q)
        if not ctx["rule"]:
            return dict(out, reason="no_rule", diagnosis="no_rule")
        out["rule"] = ctx["rule"]
        known = {b["header"]: b for b in ctx["bindings"]}
        candidates = []
        possible = []
        missing_parent = False
        if trace is not None:
            trace["bindings"] = ctx["bindings"]
        hints = [b for b in model["bindings"] if b["role"] == "measured"
                 and b["layout"] != q["layout"] and match(b, q, SCOPE + " report")]
        hint_headers = {b["header"] for b in hints}
        if confirmed_header:
            hint_headers.add(confirmed_header)
        unknown = []
        for c in q.get("cells", []):
            fields(c, "header")
            b = known.get(c["header"])
            issue = header_issue(c["header"])
            if c.get("role") in ("design", "target", "limit"):
                issue = c["role"]
            reason = issue or (b["role"] if b else "unknown_header")
            if reason == "measured":
                candidates.append((b, c))
            elif reason == "missing_parent":
                missing_parent = True
            elif reason == "unknown_header":
                if c["header"] in hint_headers:
                    reason = "unmapped_header"
                    possible.append(c)
                else:
                    unknown.append(c)
            if trace is not None:
                trace["candidates"].append(dict(cell=c, reason=reason, binding=b))
        if not candidates:
            if trace is not None:
                trace["hints"] = [b for b in hints if any(c["header"] == b["header"] for c in possible)]
            if not possible and not missing_parent:
                possible = unknown
            diagnosis = "missing_parent" if missing_parent and not possible else input_diagnosis(possible)
            return dict(out, reason="missing_measurement", diagnosis=diagnosis,
                        expected=[h for h, b in known.items() if b["role"] == "measured"])
        if len(candidates) != 1:
            return dict(out, reason="ambiguous_measurement", diagnosis="ambiguous_input")
        b, c = candidates[0]
        fields(c, "source revision location unit")
        out.update(binding=b, cell=c)
        v = number(c["value"], c["unit"])
        limit = number(out["rule"]["min_nm"])
        return dict(out, result="OK" if v >= limit else "NG",
                    nm=format(v, "f"), margin_nm=format(v-limit, "f"))
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        diagnosis = "invalid_input"
        if "cell" in out and not str(out["cell"].get("value") or "").strip():
            diagnosis = "missing_input"
        return dict(out, reason="invalid_input", diagnosis=diagnosis, detail=str(e))


def diagnosis_report(model, q, version):
    trace = dict(version=version, candidates=[], bindings=[],
                 scope={k: q.get(k) for k in (SCOPE + " report layout date").split()})
    answer = decide(model, q, trace=trace)
    trace.update(answer)
    cause = answer.get("diagnosis")
    for row in trace["candidates"]:
        if row["reason"] == "measured":
            row["reason"] = cause or "selected"
        elif row["reason"] == "unmapped_header" and cause in ("ambiguous_input", "invalid_input", "missing_input"):
            row["reason"] = cause
    cells = q.get("cells")
    if isinstance(cells, list):
        for cell in cells[len(trace["candidates"]):]:
            trace["candidates"].append(dict(cell=cell, reason=cause, binding=None))
    headers = list(dict.fromkeys(r["cell"]["header"] for r in trace["candidates"]
                                 if r["reason"] in ("unmapped_header", "unknown_header",
                                                    "selected", "ambiguous_input", "missing_parent")))
    trace["candidate_headers"] = headers
    if not cause:
        return trace
    names = "、".join(headers)
    prompts = {
        "unmapped_header": ("inspect_source", ["binding"],
                            f"{q.get('report')} {q.get('layout')} の「{names}」は実測欄ですか？"),
        "missing_input": ("retrieve_measurement", ["measurement"], "実測値と単位を確認できる資料はありますか？"),
        "ambiguous_input": ("disambiguate", ["unique_measurement"], "どの資料のどの実測セルを使いますか？"),
        "missing_parent": ("inspect_source", ["parent_header"], "CD欄の親見出しは何ですか？"),
        "invalid_input": ("verify_input", ["valid_input"], "元資料の値、単位、出典、基準日を確認できますか？"),
        "no_rule": ("find_rule", ["rule"], "対象範囲と基準日に有効な規定はどれですか？"),
        "missing_scope": ("complete_scope", answer.get("missing", []), "不足している案件条件を確認できますか？"),
    }
    action, missing, question = prompts[cause]
    if cause == "invalid_input":
        absent = {key for row in trace["candidates"] if row["reason"] == "invalid_input"
                  and isinstance(row["cell"], dict)
                  for key in ("header", "source", "revision", "location", "unit", "value")
                  if row["cell"].get(key) in (None, "")}
        if absent:
            missing = sorted(absent)
        elif answer.get("detail") in ("unit", "decimal value"):
            missing = ["unit" if answer["detail"] == "unit" else "value"]
    trace.update(next_action=action, missing=missing, question_if_unresolved=question)
    return trace


def confirms_document(binding, log_id, quote, documents):
    if not isinstance(binding, dict):
        return False
    for key in ("source", "revision", "location", "header"):
        value = binding.get(key)
        if not isinstance(value, str) or not value.strip() or value not in quote:
            return False
    return any(isinstance(doc.get("log_ids"), list) and log_id in doc["log_ids"]
               and match(doc, binding, "source revision location") for doc in documents)


def validate_finding(s, f):
    require(s["version"] == 1, "unsupported work-review version")
    require(f["id"].startswith(s["review_id"] + ":"), "finding ID mismatch")
    require(f["status"] == "ready" and f["kind"] != "question", "not ready")
    events = {e["id"]: e for e in s["log"]}
    require(len(events) == len(s["log"]), "duplicate log ID")
    require("binding_confirmation" not in f, "binding_confirmation is derived from the log")
    confirmations = []
    ok = False
    for cite in f["evidence"]:
        e = events[cite["log_id"]]
        require(cite["quote"].strip() and cite["quote"] in e["text"], "invalid quote")
        valid = e["role"] == "user" or (e["role"] == "tool" and e.get("succeeded") is True)
        ok |= valid and e["sequence"] >= s["new_from"]
        binding = e.get("confirmed_binding")
        if (e["role"] == "user" and e["sequence"] >= s["new_from"]
                and confirms_document(binding, e["id"], cite["quote"], f["documents"])):
            confirmations.append(dict(log_id=e["id"], binding=binding))
    require(ok, "no new user/tool evidence")
    if len(confirmations) == 1:
        return dict(f, binding_confirmation=confirmations[0])
    return f


def argument_values(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from argument_values(item)
    elif value is not None:
        yield str(value)


def mentions(text, value):
    # A reference to L20 or G80 does not establish L2 or G8.
    return re.search(r"(?<![a-zA-Z0-9_])" + re.escape(value) + r"(?![a-zA-Z0-9_])", text) is not None


def logged_cells(event, doc):
    """Retain only structured cells referenced by the review, never a free-text scope."""
    args = event.get("arguments")
    if not isinstance(args, dict) or not isinstance(args.get("cells"), list):
        return
    keys = (SCOPE + " report layout").split()
    if not all(isinstance(args.get(k), str) and args[k].strip() for k in keys):
        return
    for cell in args["cells"]:
        if isinstance(cell, dict) and match(doc, cell, "source revision location"):
            selected = {k: cell[k] for k in "source revision location header value unit role".split()
                        if k in cell}
            yield dict(log_id=event["id"], cells=[selected], **{k: args[k] for k in keys})


def collect_review_links(snapshot, finding):
    """Keep verifiable links, without copying the work log or tool arguments."""
    events = {e["id"]: e for e in snapshot["log"] if e["role"] == "user"
              or (e["role"] == "tool" and e.get("succeeded") is True)}
    supporting = [c["log_id"] for c in finding["evidence"] if c["log_id"] in events
                  and events[c["log_id"]]["sequence"] >= snapshot["new_from"]]
    documents = []
    observations = []
    for doc in finding["documents"]:
        ids = [key for key in doc.get("log_ids", []) if key in events]
        texts = [text for key in ids for text in
                 (events[key]["text"], *argument_values(events[key].get("arguments")))]
        if all(doc.get(k) and any(mentions(text, doc[k]) for text in texts)
               for k in ("source", "revision", "location")):
            documents.append(dict(doc, log_ids=ids))
            for key in ids:
                observations.extend(logged_cells(events[key], doc))
    return dict(review_id=snapshot["review_id"], session_id=snapshot.get("session_id"),
                supporting_log_ids=supporting, documents=documents, observations=observations)


def digest(value):
    return hashlib.sha256(dump(value).encode("utf-8")).hexdigest()


def compare(old, new, suite, confirmed=None):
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
        header = None
        if confirmed and match(confirmed, q, SCOPE + " report layout"):
            header = confirmed["header"]
        a = decide(old, q, confirmed_header=header)
        b = decide(new, q)
        rows.append(dict(name=test["name"], before=a["result"], after=b["result"],
                         previous=a, was_correct=passes(a), correct=passes(b), expect=expect, actual=b))
    return dict(tests=rows, gains=sum(r["correct"] and not r["was_correct"] for r in rows),
                regressions=sum(r["was_correct"] and not r["correct"] for r in rows),
                passed=bool(rows) and all(r["correct"] for r in rows))


def edit_covered(old, edit, target, suite, rows):
    if edit["kind"] == "rule":
        selected = [r for r in rows if r["actual"].get("rule") == target]
        # Bootstrap a scope before its first measurement mapping is available.
        if not any(b["role"] == "measured" and match(b, edit, SCOPE) for b in old["bindings"]):
            return bool(selected)
        return any(r["after"] in ("OK", "NG") for r in selected)
    if edit["role"] == "measured":
        return any(r["actual"].get("binding") == target and r["after"] in ("OK", "NG")
                   for r in rows)
    return any(t["expect"].get("reason") == "missing_measurement"
               and match(edit, t["query"], SCOPE + " report layout")
               and any(c["header"] == edit["header"] for c in t["query"].get("cells", []))
               for t in suite)


def change_code(previous, test, row, edit, target, confirmed, conflict):
    """Classify a changed expectation for one identical, previously approved input."""
    before, after = row["previous"], row["actual"]
    if edit["kind"] == "rule":
        # A newer effective rule may already supersede the proposal on this date.
        if after.get("rule") != target:
            return "rule_not_effective"
        return "rule_update" if row["correct"] else "expectation_mismatch"

    if conflict:
        return "binding_conflict"
    if edit["role"] != "measured" or not match(edit, test["query"], SCOPE + " report layout"):
        return "outside_mapping"
    change = test.get("expect_change")
    if (not isinstance(change, dict) or change.get("kind") != "resolved_mapping"
            or change.get("finding_id") != edit["finding_id"]
            or not isinstance(change.get("reason"), str) or not change["reason"].strip()):
        return "invalid_expect_change"
    if not confirmed:
        return "unconfirmed_binding"
    if any(a.get("result") != "UNKNOWN" or a.get("reason") != "missing_measurement"
           for a in (previous["expect"], before)):
        return "protected_decision"
    if before["diagnosis"] != "unmapped_header":
        return before["diagnosis"]
    if before["rule"] != after.get("rule"):
        return "rule_changed"
    if (after.get("binding") != target or after["result"] not in ("OK", "NG")
            or not row["correct"]):
        return "expectation_mismatch"
    return "resolved_mapping"


class Memory:
    def __init__(self, path, *, readonly=False):
        if readonly and path != ":memory:":
            uri = Path(path).resolve().as_uri() + "?mode=ro"
            self.db = sqlite3.connect(uri, uri=True, timeout=8)
            self.db.row_factory = sqlite3.Row
            return
        self.db = sqlite3.connect(path, timeout=8)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS evidence(id TEXT PRIMARY KEY, finding TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS review_links(finding_id TEXT PRIMARY KEY, links TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS binding_confirmations(
          draft INTEGER PRIMARY KEY, record TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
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
                validated = validate_finding(snapshot, f)
                data = dump(validated)
                self.db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)", (f["id"], data))
                require(self.finding(f["id"]) == validated, "ID collision")
                links = collect_review_links(snapshot, f)
                self.db.execute("INSERT OR IGNORE INTO review_links VALUES(?,?)",
                                (f["id"], dump(links)))
                require(self.review_links(f["id"]) == links, "review log collision")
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

    def review_links(self, fid):
        row = self.db.execute("SELECT links FROM review_links WHERE finding_id=?", (fid,)).fetchone()
        return json.loads(row[0]) if row else None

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
        result = dict(draft=cur.lastrowid, parent=v, state="pending")
        if edit["kind"] == "binding":
            existing = next((b for b in m["bindings"] if match(b, edit, KEY)), None)
            if existing:
                result.update(reason="binding_conflict", existing=existing, candidate=edit)
        return result

    def _pending(self, n):
        r = self.db.execute("SELECT * FROM drafts WHERE id=?", (n,)).fetchone()
        require(r and r["state"] == "pending", "draft unavailable")
        v, m = self.version()
        require(v == r["parent"], "stale draft, re-propose against latest version")
        p = json.loads(r["edit"])
        return v, m, p

    def draft(self, n):
        _, model, edit = self._pending(n)
        return model, apply(model, edit), edit

    def _binding_review(self, n, parent, model, edit, evidence):
        require(edit.get("role") == "measured", "expected a measured binding draft")
        candidate = {k: v for k, v in edit.items() if k not in ("kind", "finding_id")}
        existing = next((b for b in model["bindings"] if match(b, edit, KEY)), None)
        view = dict(draft=n, parent=parent, candidate=candidate, existing=existing,
                    evidence=evidence, links=self.review_links(edit["finding_id"]))
        fingerprint = digest(view)
        record = self.db.execute("SELECT record,created FROM binding_confirmations WHERE draft=?",
                                 (n,)).fetchone()
        confirmation = None
        legacy = evidence.get("binding_confirmation")
        if record:
            confirmation = dict(json.loads(record["record"]), created=record["created"])
            require(confirmation["candidate_hash"] == fingerprint, "confirmation no longer matches")
        elif legacy and legacy["binding"] == candidate:
            confirmation = dict(origin="user_log", log_id=legacy["log_id"], confirmed_binding=candidate)
        return dict(view, candidate_hash=fingerprint, confirmation=confirmation,
                    confirmation_state="confirmed" if confirmation else "unconfirmed",
                    publication_state="pending")

    def review_binding(self, n):
        parent, model, edit = self._pending(n)
        return self._binding_review(n, parent, model, edit, self.finding(edit["finding_id"]))

    def confirm_binding(self, n, reviewer, candidate_hash):
        require(reviewer.strip(), "reviewer required")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            view = self.review_binding(n)
            require(view["candidate_hash"] == candidate_hash, "review the current candidate")
            require(not view["existing"], "binding_conflict")
            require(not view["confirmation"], "already confirmed")
            require(not view["evidence"].get("binding_confirmation"), "conflicting user confirmation")
            links = view["links"]
            candidate = view["candidate"]
            require(not header_issue(candidate["header"]), "invalid measurement header")
            require(links and any(match(doc, candidate, "source revision location")
                                  for doc in links["documents"]), "unverified document log")
            for observation in links["observations"]:
                cell = observation["cells"][0]
                if match(candidate, cell, "source revision location"):
                    require(match(candidate, observation, SCOPE + " report layout")
                            and cell.get("header") == candidate["header"]
                            and cell.get("role", "measured") == "measured",
                            "candidate conflicts with logged cell or scope")
            record = dict(origin="cli", reviewer=reviewer, candidate_hash=candidate_hash,
                          finding_id=view["evidence"]["id"], confirmed_binding=candidate, links=links)
            self.db.execute("INSERT INTO binding_confirmations(draft,record) VALUES(?,?)",
                            (n, dump(record)))
            return self.review_binding(n)

    def evaluate(self, n, suite):
        parent, old, p = self._pending(n)
        new = apply(old, p)
        evidence = self.finding(p["finding_id"])
        target = {k: v for k, v in p.items() if k != "kind"}
        conflict = p["kind"] == "binding" and any(match(b, p, KEY) for b in old["bindings"])
        confirmation = None
        if p.get("role") == "measured":
            confirmation = self._binding_review(n, parent, old, p, evidence)["confirmation"]
        confirmed = confirmation["confirmed_binding"] if confirmation else None
        report = compare(old, new, suite, confirmed)
        targeted = edit_covered(old, p, target, suite, report["tests"])
        # Compare against the suite published for this parent, never caller-supplied history.
        last = self.db.execute(
            "SELECT report FROM drafts WHERE state='published' AND parent < ? ORDER BY parent DESC LIMIT 1",
            (parent,)
        ).fetchone()
        previous = json.loads(last[0])["suite"] if last else []
        inputs = {dump(t["query"]): (t, row) for t, row in zip(suite, report["tests"])}
        omitted, changes, errors = [], [], []
        for prior in previous:
            key = dump(prior["query"])
            if key not in inputs:
                omitted.append(prior["name"])
                continue
            test, row = inputs[key]
            if prior["expect"] == test["expect"]:
                continue
            code = change_code(prior, test, row, p, target, confirmed, conflict)
            changes.append(dict(name=prior["name"], old=prior["expect"], new=test["expect"],
                                before=row["previous"], after=row["actual"], code=code,
                                allowed=code in ("resolved_mapping", "rule_update"),
                                finding_id=p["finding_id"], expect_change=test.get("expect_change")))
        if conflict:
            errors.append("binding_conflict")
            report["existing_binding"] = next(b for b in old["bindings"] if match(b, p, KEY))
        if p.get("role") == "measured" and not confirmed:
            errors.append("unconfirmed_binding")
        if not targeted:
            errors.append("untested_edit")
        if omitted:
            errors.append("omitted_input")
        if len(inputs) != len(suite):
            errors.append("duplicate_input")
        if not report["passed"]:
            errors.append("expectation_mismatch")
        errors.extend(c["code"] for c in changes if not c["allowed"])
        report.update(parent=parent, edit=p, evidence=evidence, confirmation=confirmation,
                      targeted=targeted, omitted=omitted,
                      changed_expectations=changes, errors=sorted(set(errors)), passed=not errors)
        if changes and p["kind"] == "binding" and report["passed"]:
            report["diff_hash"] = digest(dict(draft=n, parent=parent, edit=p, suite=suite,
                                              evidence=evidence, confirmation=confirmation, changes=changes))
        return report

    def reject(self, n, reason):
        require(reason.strip(), "record a reason")
        with self.db:
            cur = self.db.execute("UPDATE drafts SET state='rejected',report=? "
                                  "WHERE id=? AND state='pending'", (dump({"reason":reason}), n))
            require(cur.rowcount == 1, "draft unavailable")
        return dict(draft=n, state="rejected")

    def approve(self, n, suite, actor, *, accept_diff=None):
        require(actor.strip(), "reviewer required")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            report = self.evaluate(n, suite)
            require(report["passed"], "validation failed: " + ", ".join(report["errors"]))
            require(accept_diff == report.get("diff_hash"), "review evaluate and specify --accept-diff")
            _, new, _ = self.draft(n)
            cur = self.db.execute("INSERT INTO versions(model,actor,cause) VALUES(?,?,?)",
                                  (dump(new), actor, f"draft {n}"))
            self.db.execute("UPDATE drafts SET state='published',report=? WHERE id=?",
                            (dump(dict(report, suite=suite)), n))
            return dict(version=cur.lastrowid, gains=report["gains"], regressions=report["regressions"])

    def diagnose(self, q, version=None):
        v, model = self.version(version)
        return diagnosis_report(model, q, v)

    def check(self, q):
        v, m = self.version()
        answer = dict(decide(m, q), version=v)
        with self.db:
            cur = self.db.execute("INSERT INTO decisions(version,request,response) VALUES(?,?,?)",
                                  (v, dump(q), dump(answer)))
        return dict(answer, decision_id=cur.lastrowid)

    def impact(self):
        v, m = self.version()
        legacy_version = None
        for r in self.db.execute("SELECT * FROM decisions WHERE version < ?", (v,)):
            a = json.loads(r["response"])
            a.pop("version")
            request = json.loads(r["request"])
            if "diagnosis" not in a and a["result"] == "UNKNOWN":
                # Enrich the in-memory copy only, using knowledge available at the time.
                if legacy_version != r["version"]:
                    legacy_version, legacy_model = self.version(r["version"])
                replay = decide(legacy_model, request)
                if replay.get("reason") == a["reason"]:
                    a["diagnosis"] = replay["diagnosis"]
            b = decide(m, request)
            if a != b:
                yield dict(decision_id=r["id"], old_version=r["version"], version=v, before=a, after=b)
