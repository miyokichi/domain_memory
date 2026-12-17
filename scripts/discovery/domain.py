"""Learn, check, adopt locally and run. There is no business-specific code here."""
from decimal import Decimal
import re
import unicodedata

from .common import Problem, digest, encode, identifier, many, obj, require, text
from .engine import calculate
from .journal import Journal
from .verify import cite, question, validate


def _supported(value, quote):
    if value is None or isinstance(value, bool):
        # The meaning of a categorical mapping (including yes/no) needs human review.
        return True
    if isinstance(value, dict):
        return all(_supported(v, quote) for v in value.values())
    if isinstance(value, list):
        return all(_supported(v, quote) for v in value)
    normalized = unicodedata.normalize("NFKC", quote).replace("−", "-")
    if isinstance(value, str):
        return unicodedata.normalize("NFKC", value) in normalized
    quantities = re.findall(r"[-+]?[0-9]+(?:\.[0-9]+)?", normalized)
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
    for origin in many(arg["origins"], "origins", 0, 33):
        obj(origin, ("field", "quote"))
        name = identifier(origin["field"], "origin.field")
        require(name in inputs and name not in seen, "unknown_or_duplicate_origin", name)
        seen.add(name)
        location = cite(state, dict(source=source, quote=origin["quote"]))
        origins.append(dict(location, field=name))
        if not _supported(inputs[name], origin["quote"]):
            unsupported.append(name)
    require(seen == set(inputs), "missing_origins", ", ".join(sorted(set(inputs) - seen)))
    return origins, unsupported


def _review(stream, version):
    proposal = stream.get(version, "proposal")
    return {"version": version, **proposal,
            "token": digest(stream.events[version])[:16],
            "current": version == stream.last("source", "proposal", "adoption", "issue",
                                              "question", "withdrawal", "input_correction")}


class Domain:
    def __init__(self, db_path):
        self.journal = Journal(db_path)

    def source(self, title, body, kind="document"):
        require(kind in ("document", "user", "relay"), "invalid_source_kind")
        data = {"kind": kind, "title": text(title, "title", 200), "text": text(body, "text", 64000)}
        with self.journal.open() as stream:
            return {"id": stream.append("source", data), "sha256": digest(data), "kind": kind}

    def inspect(self):
        with self.journal.open() as stream:
            return stream.state()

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
                report = validate(state, arg)
            except Problem as problem:
                report = {"passed": False, **problem.report()}
            data = {"arguments": arg, "report": report}
            version = stream.append("proposal", data)
            return {"id": version, "status": "candidate" if report["passed"] else "failed",
                    "checks": {k: v for k, v in report.items() if k != "tests"}}

    def review(self, version=None):
        with self.journal.open() as stream:
            return _review(stream, version or stream.last("proposal") or "none")

    def adopt(self, version, token):
        """The human operator is responsible for checking authority, meaning and scope."""
        with self.journal.open() as stream:
            candidate = _review(stream, version)
            require(candidate["current"], "stale_candidate")
            require(candidate["token"] == token, "review_token_mismatch")
            report = candidate["report"]
            require(report["passed"], "failed_checks")
            require(digest(validate(stream.state(), candidate["arguments"])) == digest(report),
                    "checks_changed")
            return {"id": stream.append("adoption", {"version": version, "token": token}),
                    "version": version, "status": "locally_adopted"}

    def withdraw(self, source, reason):
        with self.journal.open() as stream:
            require(any(s["id"] == source for s in stream.state()["sources"]),
                    "unknown_or_withdrawn_source")
            key = stream.append("withdrawal", {"source": source, "reason": text(reason, "reason")})
            return {"id": key, "source": source, "status": "withdrawn"}

    def run_case(self, **arg):
        obj(arg, ("version", "inputs"), ("source", "origins"))
        with self.journal.open() as stream:
            state = stream.state()
            active = state["active"]
            require(active, "no_adopted_model")
            require(active["id"] == arg["version"], "stale_version", active["id"])
            origins, unsupported = _origins(state, arg)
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
            data = {**arg, "hash": digest(model), "output": outcome, "scope": model["scope"],
                    "rules": rules, "origins": origins, "mapping": "quoted" if "source" in arg else "manual",
                    "status": "error" if "error" in outcome else
                              ("held" if outcome["result"] is None else "calculated")}
            return {"id": stream.append("run", data), **data}

    def report_error(self, **arg):
        obj(arg, ("run", "source", "quote", "question"))
        with self.journal.open() as stream:
            state = stream.state()
            run = stream.get(arg["run"], "run")
            require(run["version"] == state["active"]["id"], "stale_version")
            require(run["status"] == "calculated", "no_result_to_dispute")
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
