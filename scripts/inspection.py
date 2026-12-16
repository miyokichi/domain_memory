"""Synthetic inspection inbox, immutable observations and scoped review events."""
import argparse
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

if __package__:
    from .inspection_xlsx import read_inspections
    from .validate import ROOT, predict
else:
    from inspection_xlsx import read_inspections
    from validate import ROOT, predict

DEFAULT_DATA = ROOT / "local_data/inspection"
MAX_BYTES = 2 * 1024 * 1024


class InspectionError(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def check(ok, code="invalid_arguments"):
    if not ok:
        raise InspectionError(code)


def safe_name(name):
    return (isinstance(name, str) and 5 < len(name) <= 180 and name.lower().endswith(".xlsx")
            and not name.startswith((".", "~$")) and not re.search(r'[/\\:<>"|?*\x00-\x1f]', name)
            and not re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)\..+", name, re.I))


def inbox(base):
    folder = base / "inbox"
    folder.mkdir(parents=True, exist_ok=True)
    check(folder.resolve() == base.resolve() / "inbox", "invalid_inbox")
    return folder


def available(base):
    folder = inbox(base)
    return sorted(p.name for p in folder.iterdir() if safe_name(p.name) and
                  p.resolve().parent == folder.resolve() and not p.is_symlink() and p.is_file())


def load_sheet(base, name):
    check(safe_name(name), "invalid_filename")
    folder = inbox(base)
    path = folder / name
    check(not path.is_symlink() and path.resolve().parent == folder.resolve() and path.is_file(),
          "workbook_not_found")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    check(len(raw) <= MAX_BYTES, "workbook_too_large")
    try:
        items = read_inspections(raw)
    except ValueError as exc:
        code = str(exc)
        raise InspectionError("workbook_invalid" + ("_" + code if re.fullmatch("[a-z_]{1,60}", code) else "")) from exc
    digest = sha256(raw).hexdigest()
    for item in items:
        key = [digest, item["sheet"], item["row"]]
        item["case_id"] = sha256(json.dumps(key).encode()).hexdigest()[:24]
    return digest, items


@contextmanager
def transaction(base):
    base.mkdir(parents=True, exist_ok=True)
    path = base / "inspections.sqlite3"
    check(not path.is_symlink(), "invalid_store")
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS judgments (
            id INTEGER PRIMARY KEY, case_id TEXT, recorded_at TEXT, document TEXT,
            digest TEXT, model TEXT, model_sha256 TEXT, decision TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS by_case ON judgments(case_id, id)")
        db.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY, case_id TEXT, recorded_at TEXT, action TEXT,
            note TEXT, evidence TEXT, nm INTEGER, judgment_id INTEGER)""")
        db.execute("CREATE INDEX IF NOT EXISTS by_event ON events(case_id, id)")
        yield db


def latest(db, case_id):
    return db.execute("SELECT * FROM events WHERE case_id=? ORDER BY id DESC LIMIT 1",
                      (case_id,)).fetchone()


def case_history(base, case_id):
    with transaction(base) as db:
        rows = db.execute("SELECT * FROM judgments WHERE case_id=? ORDER BY id DESC LIMIT 20",
                          (case_id,)).fetchall()
        check(rows, "unknown_case")
        events = db.execute("SELECT * FROM events WHERE case_id=? ORDER BY id DESC LIMIT 20",
                            (case_id,)).fetchall()
        return {"case_id": case_id, "latest_limit": 20, "events": [dict(e) for e in events],
                "judgments": [{**r, "decision": json.loads(r["decision"])} for r in rows]}


def record(base, case_id, action, note, *, evidence=None, nm=None, event_id=None):
    """MCP can only report. All other actions require a separate, explicit local review."""
    check(isinstance(note, str) and 1 <= len(note.strip()) <= 500)
    with transaction(base) as db:
        judgment = db.execute("SELECT * FROM judgments WHERE case_id=? ORDER BY id DESC LIMIT 1",
                              (case_id,)).fetchone()
        check(judgment, "unknown_case")
        prev = latest(db, case_id)
        if action == "report":
            check(evidence is None and nm is None and event_id is None)
        else:
            check(prev and event_id == prev["id"], "stale_or_missing_review")
            check(isinstance(evidence, str) and 1 <= len(evidence.strip()) <= 500, "missing_evidence")
            allowed = {"report": ("correct", "confirm_original"), "correct": ("withdraw",),
                       "confirm_original": ("withdraw",), "withdraw": ("correct", "confirm_original")}
            check(action in allowed[prev["action"]], "invalid_review_transition")
            if action == "correct":
                check(type(nm) is int and 0 < nm < 2**63, "invalid_measurement")
                original = json.loads(judgment["decision"])
                check(not original.get("hold_reason"), "resolve_source_ambiguity_first")
            else:
                check(nm is None)
        cursor = db.execute("""INSERT INTO events
            (case_id,recorded_at,action,note,evidence,nm,judgment_id) VALUES (?,?,?,?,?,?,?)""",
            (case_id, now(), action, note.strip(), evidence, nm, judgment["id"]))
        return {"event_id": cursor.lastrowid, "case_id": case_id, "action": action,
                "pending": action in ("report", "withdraw")}


def reviewed_inputs(db, items):
    """Keep the original cells even when evidence corrects a measured value."""
    requests = []
    for item in items:
        event = latest(db, item["case_id"])
        request = dict(item["input"])
        if event:
            item["event_id"] = event["id"]
            item["review"] = event["action"]
            if event["action"] == "correct":
                for key in ("measured_diameter", "unit"):
                    request.pop(key, None)
                request["measured_diameter_nm"] = event["nm"]
                item["correction"] = {"nm": event["nm"], "evidence": event["evidence"]}
        requests.append(request)
    return requests


def conclusion(item, answer):
    if item.get("review") in ("report", "withdraw"):
        return {"status": "hold", "reason": "pending_review"}
    if item.get("hold_reason"):
        return {"status": "hold", "reason": item["hold_reason"]}
    return answer


def compare_sheet(base, name, source, before, after):
    """Two dates on one byte snapshot and one state, without recording hypothetical judgments."""
    check(isinstance(before, str) and isinstance(after, str) and before < after, "invalid_comparison_dates")
    digest, items = load_sheet(base, name)
    with transaction(base) as db:
        inputs = reviewed_inputs(db, items)
        requests = [dict(row, inspection_date=d) for row in inputs for d in (before, after)]
        predicted = predict(source, requests)
        check(not any(r.get("reason") == "unconfirmed_inspection_date" for r in predicted),
              "invalid_comparison_dates")
        for item, old, new in zip(items, predicted[::2], predicted[1::2], strict=True):
            old, new = conclusion(item, old), conclusion(item, new)
            if old.get("reason") == "pending_review":
                effect = "pending_review"
            elif old["status"] != new["status"]:
                effect = "status_changed"
            elif old != new:
                effect = "basis_changed"
            else:
                effect = "unchanged"
            item.update(before=old, after=new, effect=effect)
    return {"comparison_only": True, "document": name, "sha256": digest,
            "before_date": before, "after_date": after,
            "counts": dict(Counter(item["effect"] for item in items)), "results": items}


def judge_sheet(base, name, source, metadata, inspection_date=None):
    digest, items = load_sheet(base, name)
    with transaction(base) as db:
        requests = reviewed_inputs(db, items)
        if inspection_date is not None:
            for request in requests:
                request["inspection_date"] = inspection_date
        answers = predict(source, requests)
        timestamp = now()
        for item, answer in zip(items, answers, strict=True):
            final = conclusion(item, answer)
            item.update(final)
            if final != answer:
                item["calculation"] = answer
            item["inspection_date"] = inspection_date
            cursor = db.execute("""INSERT INTO judgments
                (case_id, recorded_at, document, digest, model, model_sha256, decision)
                VALUES (?,?,?,?,?,?,?)""", (item["case_id"], timestamp, name, digest, metadata["id"],
                                            metadata["model_sha256"], json.dumps(item, ensure_ascii=False)))
            item["judgment_id"] = cursor.lastrowid
    return {"document": name, "sha256": digest, "recorded_at": timestamp, "results": items}


def pending(base):
    with transaction(base) as db:
        rows = db.execute("""SELECT e.*, j.document, j.model, j.digest, j.decision
            FROM events e JOIN judgments j ON e.judgment_id=j.id
            WHERE e.id IN (SELECT max(id) FROM events GROUP BY case_id)
            AND e.action IN ('report','withdraw') ORDER BY e.id""")
        return [{**r, "decision": json.loads(r["decision"])} for r in rows]


def main():
    parser = argparse.ArgumentParser(description="合成検査の照合。規定の変更は別途 Learn と Validate で行う。")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("action", choices=["pending", "history", "correct", "withdraw", "confirm_original"])
    parser.add_argument("case_id", nargs="?")
    parser.add_argument("--event", type=int)
    parser.add_argument("--nm", type=int)
    parser.add_argument("--evidence", help="合成資料ID、版と箇所")
    parser.add_argument("--note", help="照合結果と理由")
    args = parser.parse_args()
    if args.action == "pending":
        value = pending(args.data_dir)
    elif args.action == "history":
        value = case_history(args.data_dir, args.case_id)
    else:
        value = record(args.data_dir, args.case_id, args.action, args.note,
                       evidence=args.evidence, nm=args.nm, event_id=args.event)
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (InspectionError, sqlite3.Error, OSError) as exc:
        raise SystemExit(str(exc))
