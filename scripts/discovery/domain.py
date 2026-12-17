"""Learn, check, adopt locally and run. There is no business-specific code here."""
from decimal import Decimal
import re
import unicodedata

from .common import Problem, digest, encode, identifier, many, obj, require, text
from .engine import calculate
from .impact import impact
from .journal import Journal
from .verify import bind_detail_rows, cite, question, validate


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


def _origins(state, arg):
    inputs = arg["inputs"]
    require(isinstance(inputs, dict) and len(encode(inputs)) <= 64000, "invalid_case")
    require(("source" in arg) == ("origins" in arg), "incomplete_origins")
    if "source" not in arg:
        return [], []
    source = arg["source"]
    require(any(s["id"] == source for s in state["sources"]), "unknown_or_withdrawn_source")
    origins, unsupported, seen = [], [], set()
    fields = {f["name"]: f for f in state["active"]["model"]["inputs"]}
    for origin in many(arg["origins"], "origins", 0, 33):
        obj(origin, ("field", "quote"))
        name = identifier(origin["field"], "origin.field")
        require(name in inputs and name not in seen, "unknown_or_duplicate_origin", name)
        seen.add(name)
        location = cite(state, dict(source=source, quote=origin["quote"]))
        origins.append(dict(location, field=name))
        if not _supported(inputs[name], origin["quote"], fields.get(name)):
            unsupported.append(name)
    require(seen == set(inputs), "missing_origins", ", ".join(sorted(set(inputs) - seen)))
    return origins, unsupported


def _review(stream, version):
    proposal = stream.get(version, "proposal")
    return {"version": version, **proposal,
            "token": digest(stream.events[version])[:16],
            "current": version == stream.last("source", "proposal", "adoption", "issue", "run",
                                              "question", "withdrawal", "input_correction")}


class Domain:
    def __init__(self, db_path):
        self.journal = Journal(db_path)

    def source(self, title, body, kind="document"):
        require(kind in ("document", "user", "relay"), "invalid_source_kind")
        data = {"kind": kind, "title": text(title, "title", 200), "text": text(body, "text", 64000)}
        with self.journal.open() as stream:
            return {"id": stream.append("source", data), "sha256": digest(data), "kind": kind}

    def inspect(self, *, for_learner=False):
        with self.journal.open() as stream:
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
            try:
                report = self._validate(stream, state, arg)
            except Problem as problem:
                report = {"passed": False, **problem.report()}
            data = {"arguments": arg, "report": report}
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
            comparison = impact(stream, state, arg["model"])
            report["impact"] = comparison
            if any(c["kind"] == "error" for c in comparison["changes"]):
                report.update(passed=False, error="previous_case_error")
        return report

    def review(self, version=None):
        with self.journal.open() as stream:
            return _review(stream, version or stream.last("proposal") or "none")

    def check_example(self, version, token, inputs):
        """Operator-only, ephemeral validation of an independently chosen example."""
        with self.journal.open() as stream:
            candidate = _review(stream, version)
            require(candidate["current"], "stale_candidate")
            require(candidate["token"] == token, "review_token_mismatch")
            require(candidate["report"]["passed"], "failed_checks")
            return calculate(candidate["arguments"]["model"], inputs)

    def adopt(self, version, token):
        """The human operator is responsible for checking authority, meaning and scope."""
        with self.journal.open() as stream:
            candidate = _review(stream, version)
            require(candidate["current"], "stale_candidate")
            require(candidate["token"] == token, "review_token_mismatch")
            report = candidate["report"]
            require(report["passed"], "failed_checks")
            require(digest(self._validate(stream, stream.state(), candidate["arguments"])) == digest(report),
                    "checks_changed")
            return {"id": stream.append("adoption", {"version": version, "token": token}),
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
        disputed = [i["id"] for i in state["issues"] if digest(i["input"]) == digest(inputs)]
        if active.get("withdrawn"):
            outcome = {"result": None, "reason": "withdrawn_evidence", "sources": active["withdrawn"]}
        elif state["questions"]:
            outcome = {"result": None, "reason": "open_question",
                       "questions": [q["id"] for q in state["questions"]]}
        elif disputed:
            outcome = {"result": None, "reason": "disputed_case", "issues": disputed}
        elif unsupported:
            outcome = {"result": None, "reason": "unconfirmed_mapping", "fields": unsupported}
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
        obj(arg, ("version", "inputs"), ("source", "origins"))
        with self.journal.open() as stream:
            state = stream.state()
            self._current(state, arg["version"])
            origins, unsupported = _origins(state, arg)
            return self._run(stream, state, arg, origins, unsupported, "quoted" if "source" in arg else "manual")

    def run_table(self, **arg):
        """Apply one binding atomically; preserve the exact row numbers and raw source for each result."""
        from .tables import extract
        obj(arg, ("version", "source"), ("columns", "item_columns", "key", "header_row", "reuse"))
        with self.journal.open() as stream:
            state = stream.state()
            model = self._current(state, arg["version"])
            documents = {s["id"]: s for s in state["sources"]}
            source = text(arg["source"], "source", 32)
            require(source in documents, "unknown_or_withdrawn_source", source)
            old = None
            if "reuse" in arg:
                obj(arg, ("version", "source", "reuse"))
                old = stream.get(arg["reuse"], "batch")
                require(old["binding"]["version"] == arg["version"] and
                        old["binding"]["source"] in documents, "obsolete_binding")
                arg = dict(old["binding"], source=source)
            headers, cases = extract(model, documents[source], arg)
            require(not old or old["headers"] == headers, "changed_headers")
            runs = []
            for case in cases:
                inputs = {"version": arg["version"], "inputs": case["inputs"], "source": source}
                origin = {"source": source, "lines": case["lines"], "rows": case["rows"],
                          "columns": arg["columns"], "item_columns": arg.get("item_columns", {})}
                run = self._run(stream, state, inputs, [origin], [], "table")
                runs.append({"key": case["key"], "rows": case["rows"], "id": run["id"],
                             "output": run["output"], "status": run["status"]})
            info = {"binding": arg, "headers": headers, "runs": runs}
            key = stream.append("batch", info)
            return {"id": key, **info, "rules": model["rules"], "scope": model["scope"]}

    def report_error(self, **arg):
        obj(arg, ("run", "source", "quote", "question"))
        with self.journal.open() as stream:
            state = stream.state()
            run = stream.get(arg["run"], "run")
            require(run["version"] == state["active"]["id"], "stale_version")
            require(run["status"] == "calculated" or
                    (run["status"] == "held" and ("basis" in run["output"] or "field" in run["output"])),
                    "no_result_to_dispute")
            require(not any(i["run"] == arg["run"] for i in state["issues"]), "already_reported")
            cite(state, arg, after=arg["run"])
            text(arg["question"], "question", 1500)
            info = dict(arg, input=run["inputs"], previous=run["output"])
            return {"id": stream.append("issue", info), **info}

    def correct_input(self, issue, replacement):
        """Resolve an input mistake by linking a new sourced run, without changing a rule."""
        with self.journal.open() as stream:
            state = stream.state()
            entry = stream.get(issue, "issue")
            require(any(i["id"] == issue for i in state["issues"]), "closed_issue")
            run = stream.get(replacement, "run")
            require(run["status"] == "calculated" and run.get("source") in {s["id"] for s in state["sources"]}
                    and int(run["source"][1:]) > int(entry["run"][1:]) and
                    int(replacement[1:]) > int(issue[1:]) and run["inputs"] != entry["input"],
                    "need_new_sourced_case")
            key = stream.append("input_correction", {"issue": issue, "replacement": replacement})
            return {"id": key, "status": "input_corrected", "issue": issue, "replacement": replacement}
