"""Compare an edit with recent decisions without replacing or relabelling the originals."""
from .common import Problem, digest
from .engine import calculate

LIMIT = 100


def impact(stream, state, candidate):
    active = state["active"]
    if not active:
        return None
    previous, unique = [], set()
    for event in reversed(stream.events.values()):
        if event["type"] != "run":
            continue
        data = event["data"]
        if data["version"] != active["id"]:
            continue
        # Pending disputes and withdrawn evidence are operator holds, not model predictions.
        if data["status"] == "error" or data["output"].get("reason") in (
                "open_question", "disputed_case", "withdrawn_evidence", "unconfirmed_mapping",
                "pending_revision", "superseded_input"):
            continue
        key = digest(data["inputs"])
        if key not in unique and len(previous) < LIMIT:
            previous.append((event["id"], data))
        unique.add(key)
    changes = []
    issues = {i["run"] for i in state["issues"]}
    for run, data in previous:
        old = data["output"]
        try:
            new = calculate(candidate, data["inputs"])
        except Problem as exc:
            new = {"result": None, "error": exc.code}
        if digest(old) == digest(new):
            continue
        if "error" in new:
            kind = "error"
        elif old["result"] == new["result"]:
            kind = "detail"
        elif new["result"] is None:
            kind = "now_held"
        elif old["result"] is None:
            kind = "now_decisive"
        else:
            kind = "changed"
        changes.append({"run": run, "before": old, "after": new, "kind": kind, "reported": run in issues})
    return {"checked": len(previous), "omitted": len(unique) - len(previous), "changes": changes}
