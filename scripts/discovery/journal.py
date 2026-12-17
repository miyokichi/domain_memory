"""One append-only record of the evidence, edits, decisions and cases of a business."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from .common import decode, digest, encode, require, text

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
            event = decode(body)
            require(seq == len(self.events) + 1 and digest(event) == checksum
                    and event["prev"] == self.tail and event["id"] == PREFIX.get(event["type"], "") + str(seq),
                    "history_changed", str(seq))
            self.events[event["id"]] = event
            self.tail = checksum

    def append(self, kind, data):
        seq = len(self.events) + 1
        event = {"id": PREFIX[kind] + str(seq), "type": kind,
                 "recorded": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                 "prev": self.tail, "data": data}
        body = encode(event)
        require(len(body) <= 600000, "event_too_large")
        self.tail = digest(event)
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
        pending_changes = {}
        processed = set()
        for key, event in self.events.items():
            kind, data = event["type"], event["data"]
            if kind == "source":
                state["sources"].append(dict(id=key, **data))
                if data.get("review_reason"):
                    pending_changes[key] = {"source": key, "reason": data["review_reason"], "scope": {}}
            elif kind == "revision_scope":
                pending_changes[data["source"]] = data
            elif kind == "dismiss_revision":
                pending_changes.pop(data["source"], None)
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
                if data.get("case_id"):
                    state.setdefault("superseded", []).append({"case_id": data["case_id"],
                        "signature": data["old_signature"], "replacement": data["replacement"]})
            elif kind == "withdrawal":
                withdrawn.add(data["source"])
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
        if for_learner:
            state.pop("superseded", None)
            self._select_sources(state, processed, withdrawn)
        return state

    def _select_sources(self, state, processed, withdrawn):
        """Avoid resending old case payloads. Keep evidence and work still under review."""
        keep = set()
        keep.update(r["source"] for r in state.get("revisions", []))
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
        if archive:
            state["sources"] = [s for s in state["sources"] if s["id"] not in archive]
            state["earlier_cases"] = {"count": len(archive), "note": "過去案件の原文は必要に応じて履歴で確認する。"}
