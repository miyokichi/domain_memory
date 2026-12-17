"""One append-only record of the evidence, edits, decisions and cases of a business."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from .common import Problem, encode, require, text

PREFIX = {"source": "s", "question": "q", "proposal": "p", "adoption": "a", "run": "u",
          "issue": "i", "withdrawal": "w", "input_correction": "c", "batch": "b", "mapping": "m",
          "revision_scope": "d", "dismiss_revision": "x"}


class Journal:
    """Serialize changes across MCP and the local operator. The hash chain detects accidental edits."""

    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, "
                       "body TEXT NOT NULL, checksum TEXT NOT NULL)")
            stream = Stream(db)
            yield stream


class Stream:
    def __init__(self, db):
        self.db = db
        self.tail = ""
        self.events = {}
        for seq, body, checksum in db.execute("SELECT seq,body,checksum FROM events ORDER BY seq"):
            # The writer already stores canonical UTF-8. Verify those exact bytes
            # on every read without serializing each historical case twice.
            try:
                intact = (seq == len(self.events) + 1 and
                          sha256(body.encode("utf-8")).hexdigest() == checksum)
                require(intact, "history_changed", str(seq))
                event = json.loads(body)
                require(event["prev"] == self.tail and event["id"] == PREFIX[event["type"]] + str(seq)
                        and isinstance(event["data"], dict), "history_changed", str(seq))
            except (AttributeError, ValueError, RecursionError, TypeError, KeyError) as exc:
                raise Problem("history_changed", str(seq)) from exc
            self.events[event["id"]] = event
            self.tail = checksum

    def append(self, kind, data):
        seq = len(self.events) + 1
        event = {"id": PREFIX[kind] + str(seq), "type": kind,
                 "recorded": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                 "prev": self.tail, "data": data}
        body = encode(event)
        require(len(body) <= 600000, "event_too_large")
        self.tail = sha256(body.encode("utf-8")).hexdigest()
        self.db.execute("INSERT INTO events VALUES (?,?,?)", (seq, body, self.tail))
        self.events[event["id"]] = event
        return event["id"]

    def get(self, key, kind=None):
        text(key, "id", 32)
        entry = self.events.get(key)
        require(entry and (not kind or entry["type"] == kind), "unknown_event", key)
        return entry["data"]

    def last(self, *kinds):
        return next((event["id"] for event in reversed(self.events.values())
                     if event["type"] in kinds), None)

    def state(self, *, for_learner=False):
        state = {"sources": [], "active": None, "questions": [], "issues": []}
        withdrawn = set()
        corrections = {}
        obsolete = {}
        pending_changes = {}
        dismissed = set()
        processed = set()
        for key, event in self.events.items():
            kind, data = event["type"], event["data"]
            if kind == "source":
                state["sources"].append(dict(id=key, **data))
                if data.get("review_reason"):
                    pending_changes[key] = {"source": key, "reason": data["review_reason"], "scope": {}}
            elif kind == "revision_scope":
                pending_changes[data["source"]] = data
                dismissed.discard(data["source"])
            elif kind == "dismiss_revision":
                pending_changes.pop(data["source"], None)
                dismissed.add(data["source"])
            elif kind == "question":
                state["questions"].append(dict(id=key, **data))
            elif kind == "proposal":
                # A user can refine the latest draft in a later chat. It is
                # never resolved by run_case or treated as evidence.
                arg, report = data["arguments"], data["report"]
                state["pending"] = {
                    "id": key,
                    "checked": report["passed"], "error": report.get("error"),
                    "note": "未採用。利用者が修正を求めたら採用版を base に改めて全体を提出する。"}
                if report["passed"]:
                    state["pending"].update({k: arg[k] for k in ("base", "model", "tests", "reason")})
            elif kind == "adoption":
                version = data["version"]
                proposal = self.get(version, "proposal")
                state["active"] = {"id": version, "model": proposal["arguments"]["model"],
                                   "tests": proposal["report"]["tests"]}
                state["questions"].clear()
                state["issues"].clear()
                for ref in proposal["report"]["evidence"]:
                    pending_changes.pop(ref, None)
                state.pop("pending", None)
            elif kind == "run":
                if data.get("source"):
                    processed.add(data["source"])
                state["last_run"] = {"id": key, "version": data["version"], "input": data["inputs"],
                                     "output": data["output"], "source": data.get("source")}
                if data.get("case_id"):
                    state["last_run"]["case_id"] = data["case_id"]
            elif kind == "mapping":
                state["mapping"] = {"id": key, "binding": data["binding"], "status": "awaiting_mapping"}
            elif kind == "batch":
                if data.get("confirmation") and data["confirmation"] == state.get("mapping", {}).get("id"):
                    state.pop("mapping")
                state["last_batch"] = {"id": key, "binding": data["binding"],
                                       "cases": [{"key": r["key"], "run": r["id"], "output": r["output"]}
                                                 for r in data["runs"]]}
            elif kind == "issue":
                state["issues"].append(dict(id=key, **data))
            elif kind == "input_correction":
                state["issues"] = [i for i in state["issues"] if i["id"] != data["issue"]]
                case_id = data.get("case_id")
                if data.get("confirmed_run"):
                    corrections[case_id or data["issue"]] = data
                if case_id:
                    obsolete.pop((case_id, data.get("new_signature")), None)
                    if data["old_signature"] != data.get("new_signature"):
                        obsolete[case_id, data["old_signature"]] = data["replacement"]
            elif kind == "withdrawal":
                withdrawn.add(data["source"])
                # The last correction for a case loses its basis. Restore the
                # question at the withdrawal date, never silently revert a result.
                for correction in corrections.values():
                    replacement = self.get(correction["confirmed_run"], "run")
                    if replacement["source"] != data["source"]:
                        continue
                    issue = correction["issue"]
                    old = self.get(issue, "issue")
                    if not any(i["id"] == issue or (
                            old.get("case_id") and old["case_id"] == i.get("case_id")) for i in state["issues"]):
                        state["issues"].append(dict(old, id=issue, reopened=key, input=replacement["inputs"],
                                                    previous=replacement["output"]))
        if withdrawn:
            state["sources"] = [s for s in state["sources"] if s["id"] not in withdrawn]
            active = state["active"]
            if active:
                lost = withdrawn.intersection(self.get(active["id"])["report"]["evidence"])
                if lost:
                    active["withdrawn"] = sorted(lost)
        if state.get("mapping") and (state["mapping"]["binding"]["source"] in withdrawn
                                     or state["mapping"]["binding"]["version"] != state["active"]["id"]):
            state.pop("mapping")
        changes = [v for k, v in pending_changes.items() if k not in withdrawn]
        if changes:
            state["revisions"] = changes
        if obsolete and not for_learner:
            state["superseded"] = [{"case_id": k, "signature": signature, "replacement": value}
                                    for (k, signature), value in obsolete.items()]
        if for_learner:
            self._select_sources(state, processed, withdrawn, dismissed)
            if withdrawn:
                self._omit_quotes(state, withdrawn)
        return state

    def _omit_quotes(self, state, withdrawn):
        """Remove direct copies in routine context. Do not rewrite the underlying audit trail."""
        def reference(ref):
            if ref["source"] not in withdrawn:
                return ref
            return dict({k: v for k, v in ref.items() if k != "quote"}, withdrawn=True)

        active = state["active"]
        if active and active.get("withdrawn"):
            model = dict(active["model"])
            for group in ("rules", "concepts"):
                if group in model:
                    model[group] = [dict(r, citations=[reference(ref) for ref in r["citations"]])
                                    for r in model[group]]
            active["model"] = model
        draft = state.get("pending")
        if draft and draft["checked"]:
            lost = withdrawn.intersection(self.get(draft["id"])["report"]["evidence"])
            if lost:
                state["pending"] = {"id": draft["id"], "checked": False, "withdrawn": sorted(lost),
                                    "note": "根拠が撤回されたため再提出が必要です。"}
        for query in state["questions"]:
            query["observations"] = [reference(ref) for ref in query["observations"]]
            if "observed" in query.get("probe", {}):
                observed = [reference(ref) for ref in query["probe"]["observed"]]
                query["probe"] = dict(query["probe"], observed=observed)
        state["issues"] = [reference(issue) for issue in state["issues"]]

    def _select_sources(self, state, processed, withdrawn, dismissed):
        """Avoid resending old case payloads. Keep evidence and work still under review."""
        keep = set()
        keep.update(r["source"] for r in state.get("revisions", []))
        if "mapping" in state:
            keep.add(state["mapping"]["binding"]["source"])
        for key in ("active", "pending"):
            proposal = state.get(key)
            if proposal and "model" in proposal:
                keep.update(self.get(proposal["id"])["report"]["evidence"])
        for question in state["questions"]:
            keep.update(o["source"] for o in question["observations"])
        for issue in state["issues"]:
            keep.add(issue["source"])
            keep.add(self.get(issue["run"]).get("source"))
        for key in ("last_run", "last_batch"):
            if key in state:
                record = state[key]
                source = record.get("binding", record).get("source")
                if source in withdrawn:
                    del state[key]
                else:
                    keep.add(source)
        archive = processed - keep - withdrawn
        reviewed = dismissed - keep - withdrawn - archive
        excluded = archive | reviewed
        if excluded:
            state["sources"] = [s for s in state["sources"] if s["id"] not in excluded]
        if archive:
            state["earlier_cases"] = {"count": len(archive), "note": "過去案件の原文は必要に応じて履歴で確認する。"}
        if reviewed:
            state["dismissed_sources"] = {"count": len(reviewed), "note": "利用者が変更不要と確認した資料を省略。"}
