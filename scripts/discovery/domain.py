"""Learn, check, adopt locally and run. There is no business-specific code here."""
from copy import deepcopy
from decimal import Decimal
import re
import unicodedata

from .common import Problem, digest, encode, identifier, many, number, obj, require, text
from .engine import calculate
from .impact import difference, impact
from .independent import OperatorChecks, signature
from .journal import Journal
from .revisions import affected, check_scope, covers, expand_sql_edit, suspect
from .verify import bind_detail_rows, cite, question, validate


ISSUE_CATEGORIES = {
    "unknown": ("原因は未確認", "原票、規定、実際の結果のどこが異なりますか？"),
    "input": ("入力や転記", "原票で確認した正しい値と単位は何ですか？"),
    "exception": ("例外の可能性", "例外に該当する条件とその根拠は何ですか？"),
    "revision": ("規定の改訂", "改訂の根拠と対象、適用期間を確認できますか？"),
    "interpretation": ("解釈の違い", "どの記載をどう解釈すべきか確認できますか？"),
}


def _reviewable(run):
    return run["status"] == "calculated" or (run["status"] == "held" and
                                             ("basis" in run["output"] or "field" in run["output"]))


def _supported(value, quote, spec=None):
    if value is None:
        return True
    if isinstance(value, dict):
        return all(_supported(v, quote) for v in value.values())
    if isinstance(value, list):
        return all(_supported(v, quote) for v in value)
    normalized = unicodedata.normalize("NFKC", quote).replace("−", "-")
    if isinstance(value, bool):
        markers = set(re.findall(r"(?<![a-z])(?:true|false)(?![a-z])", normalized.lower()))
        return markers == {str(value).lower()}
    if isinstance(value, str):
        target = unicodedata.normalize("NFKC", value)
        if target not in normalized:
            return False
        if spec and spec["type"] == "text" and spec.get("choices"):
            # A short category can occur inside a longer category with opposite
            # meaning. Match the longest tokens first and hold mixed quotations.
            labels = sorted((unicodedata.normalize("NFKC", label) for label in spec["choices"]),
                            key=len, reverse=True)
            found = set(re.findall("|".join(re.escape(label) for label in labels), normalized))
            return found == {target}
        return True
    normalized = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", normalized)
    if spec and spec.get("unit"):
        unit = unicodedata.normalize("NFKC", spec["unit"]).strip()
        marks = re.findall(r"\d\s*([a-zA-ZμΩ°%]+(?:/[a-zA-ZμΩ°%]+)?)", normalized)
        if any(mark != unit for mark in marks):
            return False
    quantities = re.findall(r"[-+]?[0-9]+(?:\.[0-9]+)?", normalized)
    if spec and len(set(quantities)) > 1:
        return False
    return any(Decimal(q) == Decimal(str(value)) for q in quantities)


def _whole_value(value, spec, location, body):
    """A substring can be an exact quote and still cut through the actual token."""
    if not spec or value is None:
        return True
    normalize = lambda s: unicodedata.normalize("NFKC", s).replace("−", "-")
    start, quote = location["offset"], location["quote"]
    end = start + len(quote)
    left = normalize(body[max(0, start-1024):start])
    right = normalize(body[end:end+1024])
    piece = normalize(quote)
    if type(value) in (int, float):
        if re.match(r"^[0-9]", piece) and re.search(r"(?:[0-9+-]|[0-9][.,])$", left):
            return False
        if re.search(r"[0-9]$", piece) and re.match(r"(?:[0-9]|[.,][0-9])", right):
            return False
    if spec["type"] == "text" and spec.get("choices") and type(value) is str:
        token = normalize(value)
        context = left + piece + right
        for alternative in spec["choices"]:
            longer = normalize(alternative)
            if longer != token and token in longer:
                for match in re.finditer(re.escape(longer), context):
                    if match.start() < len(left) + len(piece) and match.end() > len(left):
                        return False
    return True


def _origins(state, arg):
    inputs = arg["inputs"]
    require(isinstance(inputs, dict) and len(encode(inputs)) <= 64000, "invalid_case")
    require(("source" in arg) == ("origins" in arg), "incomplete_origins")
    if "source" not in arg:
        return [], []
    source = arg["source"]
    body = _document(state, source)["text"]
    origins, unsupported, seen = [], [], set()
    fields = {f["name"]: f for f in state["active"]["model"]["inputs"]}
    for origin in many(arg["origins"], "origins", 0, 33):
        obj(origin, ("field", "quote"))
        name = identifier(origin["field"], "origin.field")
        require(name in inputs and name not in seen, "unknown_or_duplicate_origin", name)
        seen.add(name)
        location = cite(state, dict(source=source, quote=origin["quote"]))
        origins.append(dict(location, field=name))
        if (not _supported(inputs[name], origin["quote"], fields.get(name)) or
                not _whole_value(inputs[name], fields.get(name), location, body)):
            unsupported.append(name)
    require(seen == set(inputs), "missing_origins", ", ".join(sorted(set(inputs) - seen)))
    return origins, unsupported


def _review(stream, version):
    proposal = stream.get(version, "proposal")
    checks = OperatorChecks(stream)
    independent = (checks.report(version, proposal["arguments"]["model"], proposal["report"]["tests"])
                   if proposal["report"]["passed"] else None)
    if independent:
        independent["uncovered"] = [
            revision["source"] for revision in stream.state().get("revisions", [])
            if not any(v["matched"] and v["version"] == version and covers(revision["scope"], v["input"])
                       and "basis" in v["actual"] for v in independent["results"])]
        independent["ready"] = independent["ready"] and not independent["uncovered"]
    return {"version": version, **proposal,
            "independent": independent,
            "token": digest([stream.events[version], checks.tail])[:16],
            "current": version == stream.last("source", "proposal", "adoption", "issue", "run",
                                              "question", "withdrawal", "input_correction", "mapping",
                                              "revision_scope", "dismiss_revision")}


def _same_case(issue, arg):
    if issue.get("case_id") and arg.get("case_id"):
        return issue["case_id"] == arg["case_id"]
    # Legacy, manual and anonymous rows have no persistent identity. In that
    # case be conservative about permutations, preserving duplicate counts.
    return signature(issue["input"]) == signature(arg["inputs"])


def _document(state, key):
    text(key, "source", 32)
    doc = next((s for s in state["sources"] if s["id"] == key), None)
    require(doc, "unknown_or_withdrawn_source", key)
    return doc


class Domain:
    def __init__(self, db_path):
        self.journal = Journal(db_path)

    @staticmethod
    def _source_data(state, title, body, kind):
        require(kind in ("document", "user", "relay"), "invalid_source_kind")
        data = {"kind": kind, "title": text(title, "title", 200), "text": text(body, "text", 64000)}
        risk = suspect(state, data)
        if risk:
            data["review_reason"] = risk
        return data

    def source(self, title, body, kind="document"):
        with self.journal.open() as stream:
            data = self._source_data(stream.state(), title, body, kind)
            return {"id": stream.append("source", data), "sha256": digest(data), "kind": kind,
                    **({"pending_revision": data["review_reason"]} if "review_reason" in data else {})}

    def preview_message(self, body):
        """Assemble a prospective chat turn in memory only. Never append this message."""
        with self.journal.open() as stream:
            data = self._source_data(stream.state(), "対話", body, "user")
            key = f"s{len(stream.events)+1}"
            stream.events[key] = {"id": key, "type": "source", "data": data}
            return stream.state(for_learner=True)

    def scope_revision(self, source, reason, scope):
        with self.journal.open() as stream:
            state = stream.state()
            _document(state, source)
            require(state["active"], "no_adopted_model")
            data = {"source": source, "reason": text(reason, "reason", 1000),
                    "scope": check_scope(state["active"]["model"], scope)}
            return {"id": stream.append("revision_scope", data), **data}

    def dismiss_revision(self, source, reason):
        with self.journal.open() as stream:
            state = stream.state()
            require(any(r["source"] == source for r in state.get("revisions", [])), "unknown_revision")
            data = {"source": source, "reason": text(reason, "reason", 1000)}
            return {"id": stream.append("dismiss_revision", data), **data}

    def inspect(self, *, for_learner=False, table=None):
        with self.journal.open() as stream:
            if table is not None:
                state = stream.state()
                active = state["active"]
                if for_learner and active and active.get("withdrawn"):
                    active = stream.state(for_learner=True)["active"]
                return {"active": active, "sources": [_document(state, table)]}
            return stream.state(for_learner=for_learner)

    def history(self, event=None, limit=30):
        with self.journal.open() as stream:
            if event:
                stream.get(event)
                return stream.events[event]
            require(type(limit) is int and 1 <= limit <= 200, "invalid_limit")
            return {"events": [{k: e[k] for k in ("id", "recorded", "type")}
                               for e in list(stream.events.values())[-limit:]], "head": stream.tail}

    def ask_user(self, **arg):
        with self.journal.open() as stream:
            info = question(stream.state(), arg)
            return {"id": stream.append("question", info), **info}

    def propose_model(self, **arg):
        require(len(encode(arg)) <= 180000, "proposal_too_large")
        with self.journal.open() as stream:
            state = stream.state()
            original = arg
            try:
                arg = expand_sql_edit(state["active"], arg)
                require(len(encode(arg)) <= 180000, "proposal_too_large")
                report = self._validate(stream, state, arg)
            except Problem as problem:
                report = {"passed": False, **problem.report()}
            data = {"arguments": arg, "report": report}
            if arg is not original:
                data["sql_edit"] = original["model"]["sql"]
            version = stream.append("proposal", data)
            revised = bind_detail_rows(arg, report)
            if revised is not None:
                try:
                    second = self._validate(stream, state, revised)
                except Problem as exc:
                    second = {"passed": False, **exc.report()}
                if second["passed"]:
                    data = {"arguments": revised, "report": second, "repair_of": version}
                    version = stream.append("proposal", data)
                    report = second
            return {"id": version, "status": "candidate" if report["passed"] else "failed",
                    **({"repair_of": data["repair_of"]} if "repair_of" in data else {}),
                    "checks": {k: v for k, v in report.items() if k != "tests"}}

    @staticmethod
    def _validate(stream, state, arg):
        report = validate(state, arg)
        if report["passed"] and state["active"]:
            overflow = []
            comparison = impact(stream, state, arg["model"], overflow=overflow)
            report["impact"] = comparison
            scopes = [r["scope"] for r in state.get("revisions", [])]
            restricted = scopes and all(scopes)
            changes = comparison["changes"] + overflow
            failures = [c["run"] for c in changes if c["kind"] == "error"]
            if failures:
                report.update(passed=False, error="previous_case_error", failed_runs=failures[:100],
                              detail="、".join(failures[:10]))
            elif restricted:
                outside = []
                for change in changes:
                    if change["reported"] or change["kind"] == "detail":
                        continue
                    case = stream.get(change["run"], "run")["inputs"]
                    if not any(affected(scope, case) for scope in scopes):
                        outside.append(change["run"])
                if outside:
                    report.update(passed=False, error="outside_revision_scope",
                                  outside=outside, detail="、".join(outside[:10]))
        return report

    def review(self, version=None):
        from .challenges import suggest
        with self.journal.open() as stream:
            review = _review(stream, version or stream.last("proposal") or "none")
        check = review["independent"]
        if review["current"] and check and "closed" not in check:
            check["suggestions"] = suggest(review["arguments"]["model"], review["report"]["tests"],
                                           check["results"])
        return review

    def amend_test(self, version, test, expected, source, quote, reason):
        """Correct one public test after consulting its source. Keep the rejected proposal."""
        text(reason, "reason", 1000)
        identifier(test, "test")
        require(number(expected) or isinstance(expected, str) and text(expected, "expected", 1024),
                "invalid_expected_value")
        with self.journal.open() as stream:
            current = _review(stream, version)
            require(current["current"], "stale_candidate")
            state = stream.state()
            report = current["report"]
            require(not report["passed"] and any(f["id"] == test for f in report.get("failures", [])),
                    "not_a_failed_test", test)
            require(source in report["evidence"], "missing_rule_evidence", source)
            cite(state, {"source": source, "quote": quote})
            arg = deepcopy(current["arguments"])
            row = next((t for t in arg["tests"] + arg.get("changes", []) if t["id"] == test), None)
            # A regression inherited unchanged must go through a fresh, cited change.
            require(row, "inherited_test", test)
            before = row["expect"]["result"]
            require(before is not None and expected != before, "unchanged_test", test)
            row["expect"]["result"] = expected
            note = {"version": version, "test": test, "before": before, "expected": expected,
                    "source": source, "quote": quote, "reason": reason}
            result = self._validate(stream, state, arg)
            data = {"arguments": arg, "report": result, "test_amendment": note}
            if current.get("sql_edit"):
                data["sql_edit"] = current["sql_edit"]
            key = stream.append("proposal", data)
            return {"id": key, "status": "candidate" if result["passed"] else "failed",
                    "checks": {k: v for k, v in result.items() if k != "tests"}}

    def changes(self, version=None):
        """Local, full comparison against decisions available at proposal time."""
        with self.journal.open() as stream:
            key = version or stream.last("proposal")
            require(key, "no_proposal")
            proposal = stream.get(key, "proposal")
            require(proposal["report"]["passed"] or "impact" in proposal["report"], "failed_checks")
            arg = proposal["arguments"]
            adopted = [e["data"]["version"] for e in stream.events.values() if e["type"] == "adoption"]
            result = {"version": key, "base": arg["base"], "reason": arg["reason"],
                      "adopted": key in adopted, "versions": adopted, "changes": []}
            if arg["base"] == "new":
                return result
            prior = stream.get(arg["base"], "proposal")["arguments"]["model"]
            issues = [stream.get(i["issue"], "issue") for i in arg.get("resolutions", [])]
            state = {"active": {"id": arg["base"]}, "issues": issues}
            result["changes"] = difference(prior, arg["model"])
            result["impact"] = impact(stream, state, arg["model"], before=key, limit=None)
            if "outside" in proposal["report"]:
                result["outside"] = proposal["report"]["outside"]
            return result

    def check_example(self, version, token, inputs):
        """A diagnostic preview alone cannot qualify a model for adoption."""
        with self.journal.open() as stream:
            candidate = _review(stream, version)
            require(candidate["current"], "stale_candidate")
            require(candidate["token"] == token, "review_token_mismatch")
            require(candidate["report"]["passed"], "failed_checks")
            return calculate(candidate["arguments"]["model"], inputs)

    def verify_example(self, version, token, inputs, expected):
        with self.journal.open() as stream:
            candidate = _review(stream, version)
            require(candidate["current"], "stale_candidate")
            require(candidate["token"] == token, "review_token_mismatch")
            require(candidate["report"]["passed"], "failed_checks")
            return OperatorChecks(stream).record(candidate, inputs, expected)

    def retire_example(self, key, reason):
        with self.journal.open() as stream:
            return {"id": OperatorChecks(stream).retire(key, reason), "retired": key}

    def adopt(self, version, token):
        """The human operator is responsible for checking authority, meaning and scope."""
        with self.journal.open() as stream:
            candidate = _review(stream, version)
            require(candidate["current"], "stale_candidate")
            require(candidate["token"] == token, "review_token_mismatch")
            report = candidate["report"]
            require(report["passed"], "failed_checks")
            independent = candidate["independent"]
            require(not independent["failed"], "independent_mismatch", ", ".join(independent["failed"]))
            require(not independent.get("closed", {}).get("remaining"), "full_table_required")
            require(not independent["uncovered"], "revision_examples_required",
                    ", ".join(independent["uncovered"]))
            require(independent["ready"], "independent_example_required")
            require(digest(self._validate(stream, stream.state(), candidate["arguments"])) == digest(report),
                    "checks_changed")
            private = OperatorChecks(stream)
            adoption = {"version": version, "token": token,
                        "operator_seal": {"seq": private.count, "checksum": private.tail}}
            return {"id": stream.append("adoption", adoption),
                    "version": version, "status": "locally_adopted"}

    def withdraw(self, source, reason):
        with self.journal.open() as stream:
            require(any(s["id"] == source for s in stream.state()["sources"]),
                    "unknown_or_withdrawn_source")
            key = stream.append("withdrawal", {"source": source, "reason": text(reason, "reason")})
            return {"id": key, "source": source, "status": "withdrawn"}

    @staticmethod
    def _run(stream, state, arg, origins, unsupported, mapping):
        active = state["active"]
        inputs, model = arg["inputs"], active["model"]
        disputed = [i["id"] for i in state["issues"]
                    if _same_case(i, arg) or i["id"] == arg.get("correction_for")]
        obsolete = [v["replacement"] for v in state.get("superseded", [])
                    if v["case_id"] == arg.get("case_id") and v["signature"] == signature(inputs)]
        revisions = [r["source"] for r in state.get("revisions", []) if affected(r["scope"], inputs)]
        if active.get("withdrawn"):
            outcome = {"result": None, "reason": "withdrawn_evidence", "sources": active["withdrawn"]}
        elif revisions:
            outcome = {"result": None, "reason": "pending_revision", "sources": revisions}
        elif state["questions"]:
            outcome = {"result": None, "reason": "open_question",
                       "questions": [q["id"] for q in state["questions"]]}
        elif unsupported:
            outcome = {"result": None, "reason": "unconfirmed_mapping", "fields": unsupported}
        elif disputed:
            outcome = {"result": None, "reason": "disputed_case", "issues": disputed}
        elif obsolete:
            outcome = {"result": None, "reason": "superseded_input", "replacements": obsolete}
        else:
            try:
                outcome = calculate(model, inputs)
            except Problem as problem:
                outcome = {"result": None, "reason": "model_error", **problem.report()}
        rules = [dict(r, citations=[cite(state, c) for c in r["citations"]])
                 for r in model["rules"] if r["id"] in outcome.get("basis", "").split(",")]
        data = {**arg, "hash": digest(model), "purpose": model["purpose"], "output": outcome, "scope": model["scope"],
                "rules": rules, "origins": origins, "mapping": mapping,
                "status": "error" if "error" in outcome else
                          ("held" if outcome["result"] is None else "calculated")}
        return {"id": stream.append("run", data), **data}

    @staticmethod
    def _current(state, version):
        active = state["active"]
        require(active, "no_adopted_model")
        require(active["id"] == version, "stale_version", active["id"])
        return active["model"]

    def run_case(self, **arg):
        obj(arg, ("version", "inputs"), ("source", "origins", "case_id", "correction_for"))
        with self.journal.open() as stream:
            state = stream.state()
            self._current(state, arg["version"])
            origins, unsupported = _origins(state, arg)
            if "case_id" in arg:
                key = text(arg["case_id"], "case_id", 160)
                require(key.strip() == key, "invalid_case_id")
                if "source" in arg:
                    body = _document(state, arg["source"])["text"]
                    require(re.search(r"(?<![a-zA-Z0-9_-])" + re.escape(key) + r"(?![a-zA-Z0-9_-])", body),
                            "case_id_not_in_source", key)
            if "correction_for" in arg:
                issue = next((i for i in state["issues"] if i["id"] == arg["correction_for"]), None)
                require(issue and origins, "need_new_sourced_case")
                require(issue.get("case_id") == arg.get("case_id"), "different_case")
            return self._run(stream, state, arg, origins, unsupported, "quoted" if "source" in arg else "manual")

    def table_options(self, source, header_row=1):
        """Read-only local form. Only reuse a confirmed mapping for an unchanged layout."""
        from .selector import suggest
        from .tables import read_header, layout
        with self.journal.open() as stream:
            state = stream.state()
            active = state["active"]
            require(active, "no_adopted_model")
            model = self._current(state, active["id"])
            doc = _document(state, source)
            headings, rows = read_header(doc, header_row)
            stamp = layout(doc, header_row)
            valid = {s["id"] for s in state["sources"]}
            info = {"version": active["id"], "source": source, "header_row": header_row,
                    "model": model, "headers": list(headings), "sample": []}
            for index, _, values in rows:
                if index > header_row:
                    info["sample"].append({h: values.get(pos) for h, pos in headings.items()})
                    if len(info["sample"]) >= 3:
                        break
            for event in reversed(stream.events.values()):
                batch = event["data"]
                if event["type"] != "batch" or not batch.get("confirmation"):
                    continue
                view = stream.get(batch["confirmation"], "mapping")
                if view["layout"] != stamp or view["binding"]["version"] != active["id"]:
                    continue
                if view["binding"]["source"] not in valid:
                    break
                if batch["binding"]["source"] in valid:
                    info.update(reuse=event["id"], binding=dict(view["binding"], source=source))
                    break
            info["suggestion"] = suggest(info)
            return info

    def run_table(self, **arg):
        """Unreviewed column choices yield a preview only. Reuse is explicit."""
        obj(arg, ("version", "source"), ("columns", "item_columns", "key", "header_row", "reuse", "suggest"))
        if "suggest" in arg:
            obj(arg, ("version", "source", "suggest"), ("header_row",))
            require(arg["suggest"] is True, "invalid_suggestion")
            info = self.table_options(arg["source"], arg.get("header_row", 1))
            require(info["version"] == arg["version"], "stale_version")
            draft = info["suggestion"]
            if draft["missing"]:
                return {"status": "needs_mapping", "headers": info["headers"], **draft}
            # A successful suggestion creates a preview via the normal validation route.
            return self._bind(draft["binding"], draft["reasons"])
        return self._bind(arg)

    def _bind(self, arg, reasons=None):
        from .tables import extract, layout, preview
        with self.journal.open() as stream:
            state = stream.state()
            model = self._current(state, arg["version"])
            doc = _document(state, arg["source"])
            if "reuse" not in arg:
                headers, cases = extract(model, doc, arg)
                data = preview(model, doc, arg, headers, cases)
                if reasons:
                    data["reasons"] = reasons
                return {"id": stream.append("mapping", data), **data}
            obj(arg, ("version", "source", "reuse"))
            old = stream.get(arg["reuse"], "batch")
            require(old.get("confirmation"), "unconfirmed_binding")
            review = stream.get(old["confirmation"], "mapping")
            sources = {s["id"] for s in state["sources"]}
            require(old["binding"]["version"] == arg["version"] and old["binding"]["source"] in sources
                    and review["binding"]["source"] in sources, "obsolete_binding")
            binding = dict(review["binding"], source=arg["source"])
            headers, cases = extract(model, doc, binding)
            require(review["headers"] == headers and
                    review["layout"] == layout(doc, binding.get("header_row", 1)), "changed_headers")
            # A later correction to the same layout invalidates earlier choices.
            for e in reversed(stream.events.values()):
                if e["type"] == "batch" and e["data"].get("confirmation"):
                    latest = stream.get(e["data"]["confirmation"], "mapping")
                    if latest["layout"] == review["layout"] and latest["binding"]["version"] == arg["version"]:
                        require(e["data"]["confirmation"] == old["confirmation"], "obsolete_binding")
                        break
            return self._batch(stream, state, binding, headers, cases, old["confirmation"])

    @staticmethod
    def _mapping(stream, state, key):
        key = key or state.get("mapping", {}).get("id")
        require(key and key == state.get("mapping", {}).get("id"), "stale_mapping")
        return {"id": key, **stream.get(key, "mapping"), "token": digest(stream.events[key])[:16]}

    def review_mapping(self, key=None):
        with self.journal.open() as stream:
            return self._mapping(stream, stream.state(), key)

    def confirm_mapping(self, key, token):
        """Operator-only. Re-read the exact immutable source in this transaction."""
        from .tables import extract
        with self.journal.open() as stream:
            state = stream.state()
            review = self._mapping(stream, state, key)
            require(token == review["token"], "review_token_mismatch")
            binding = review["binding"]
            model = self._current(state, binding["version"])
            doc = _document(state, binding["source"])
            headers, cases = extract(model, doc, binding)
            return self._batch(stream, state, binding, headers, cases, key)

    def _batch(self, stream, state, binding, headers, cases, confirmation):
        model = state["active"]["model"]
        runs = []
        for case in cases:
            inputs = {"version": binding["version"], "inputs": case["inputs"], "source": binding["source"]}
            if "key" in binding:
                inputs["case_id"] = case["key"]
            origin = {"source": binding["source"], "lines": case["lines"], "rows": case["rows"],
                      "columns": binding["columns"], "item_columns": binding.get("item_columns", {})}
            run = self._run(stream, state, inputs, [origin], [], "table")
            runs.append({"key": case["key"], "rows": case["rows"], "id": run["id"],
                         "output": run["output"], "status": run["status"]})
        info = {"binding": binding, "headers": headers, "runs": runs, "confirmation": confirmation}
        key = stream.append("batch", info)
        rules = [] if state["active"].get("withdrawn") else model["rules"]
        return {"id": key, **info, "rules": rules, "scope": model["scope"]}

    def recent_runs(self, limit=100):
        """Local picker. A typed ID also works for older decisions of this version."""
        require(type(limit) is int and 1 <= limit <= 100, "invalid_limit")
        with self.journal.open() as stream:
            state = stream.state()
            active = state["active"]
            require(active, "no_adopted_model")
            choices = []
            for event in reversed(stream.events.values()):
                run = event["data"]
                if event["type"] != "run" or run["version"] != active["id"] or not _reviewable(run):
                    continue
                if any(_same_case(issue, run) for issue in state["issues"]):
                    continue
                item = {k: run[k] for k in ("version", "case_id", "source", "inputs", "output") if k in run}
                choices.append(dict(id=event["id"], **item))
                if len(choices) == limit:
                    break
            return choices

    def flag(self, run, category, note):
        """Record a local observation and open the associated dispute in one transaction."""
        require(type(category) is str and category in ISSUE_CATEGORIES, "invalid_issue_category")
        text(note, "note", 1500)
        with self.journal.open() as stream:
            data = self._source_data(stream.state(), "担当者の指摘", note, "user")
            source = stream.append("source", data)
            arg = dict(run=run, source=source, quote=note, category=category, question=ISSUE_CATEGORIES[category][1])
            return self._report(stream, arg)

    def report_error(self, **arg):
        obj(arg, ("run", "source", "quote", "question"), ("category",))
        category = arg.get("category", "unknown")
        require(type(category) is str and category in ISSUE_CATEGORIES, "invalid_issue_category")
        with self.journal.open() as stream:
            return self._report(stream, arg)

    @staticmethod
    def _report(stream, arg):
        state = stream.state()
        run = stream.get(arg["run"], "run")
        require(run["version"] == state["active"]["id"], "stale_version")
        require(_reviewable(run), "no_result_to_dispute")
        require(not any(i["run"] == arg["run"] or _same_case(i, run) for i in state["issues"]),
                "already_reported")
        cite(state, arg, after=arg["run"])
        text(arg["question"], "question", 1500)
        info = dict(arg, input=run["inputs"], previous=run["output"])
        if run.get("case_id"):
            info["case_id"] = run["case_id"]
        return {"id": stream.append("issue", info), **info}

    def correct_input(self, issue, replacement):
        """Resolve an input mistake by linking a new sourced run, without changing a rule."""
        with self.journal.open() as stream:
            state = stream.state()
            entry = next((i for i in state["issues"] if i["id"] == issue), None)
            require(entry, "closed_issue")
            run = stream.get(replacement, "run")
            require(run.get("source") in {s["id"] for s in state["sources"]}
                    and int(run["source"][1:]) > int(entry.get("reopened", entry["run"])[1:]) and
                    int(replacement[1:]) > int(entry.get("reopened", issue)[1:]) and
                    ("reopened" in entry or signature(run["inputs"]) != signature(entry["input"])),
                    "need_new_sourced_case")
            self._current(state, run["version"])
            require(entry.get("case_id") == run.get("case_id"), "different_case")
            require(entry.get("case_id") or run.get("correction_for") == issue,
                    "unlinked_correction")
            require(run["status"] == "calculated" or run["output"].get("reason") == "disputed_case",
                    "need_new_sourced_case")
            # Re-evaluate with only this issue removed. No unrelated hold may be bypassed.
            clean = dict(state, issues=[i for i in state["issues"] if i["id"] != issue])
            clean["superseded"] = [s for s in state.get("superseded", []) if s["case_id"] != entry.get("case_id")]
            arg = {k: run[k] for k in ("inputs", "source", "case_id", "version") if k in run}
            result = self._run(stream, clean, arg, run["origins"], [], run["mapping"])
            require(result["status"] == "calculated", "correction_still_held")
            data = {"issue": issue, "replacement": replacement, "confirmed_run": result["id"],
                    "old_signature": signature(entry["input"]), "new_signature": signature(run["inputs"]),
                    "case_id": entry.get("case_id")}
            key = stream.append("input_correction", data)
            return {"id": key, "status": "input_corrected", "output": result["output"], **data}
