"""Compare an edit with recent decisions without replacing or relabelling the originals."""
from .common import Problem, digest
from .engine import calculate

LIMIT = 100


def impact(stream, state, candidate, *, before=None, limit=LIMIT):
    active = state["active"]
    if not active:
        return None
    previous, unique = [], set()
    for event in reversed(stream.events.values()):
        if before and int(event["id"][1:]) >= int(before[1:]):
            continue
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
        key = digest([data.get("case_id"), data["inputs"]])
        if key not in unique and (limit is None or len(previous) < limit):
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
        changes.append({"run": run, "before": old, "after": new, "kind": kind, "reported": run in issues,
                        **({"case_id": data["case_id"]} if data.get("case_id") else {})})
    return {"checked": len(previous), "omitted": len(unique) - len(previous), "changes": changes}


def difference(old, new):
    """Compare named rules, evidence and fields as well as the calculation."""
    changes = []
    for group, key in (("rules", "id"), ("concepts", "field"), ("inputs", "name"), ("items", "name")):
        prior = {item[key]: item for item in old.get(group, [])}
        after = {item[key]: item for item in new.get(group, [])}
        for name in sorted(set(prior) | set(after)):
            if prior.get(name) != after.get(name):
                changes.append({"group": group, "name": name, "before": prior.get(name), "after": after.get(name)})
    for name in ("purpose", "scope", "sql", "result_type"):
        if old.get(name) != new.get(name):
            changes.append({"group": name, "name": "", "before": old.get(name), "after": new.get(name)})
    if old.get("min_items", 0) != new.get("min_items", 0):
        changes.append({"group": "min_items", "name": "", "before": old.get("min_items", 0),
                        "after": new.get("min_items", 0)})
    return changes
