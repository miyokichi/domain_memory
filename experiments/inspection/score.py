"""Rescore the frozen synthetic inspection trial offline. No runtime imports."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


TRIAL_HASH = "b5daaa55571eff2d076c56435b0bd60dffede3989c1e3db8936dccb2f394e6c4"
CONDITIONS = ("current", "notes", "tool", "answer")


def load():
    trial = json.loads(Path(__file__).with_name("trial.json").read_bytes())
    canonical = json.dumps(trial, ensure_ascii=False, sort_keys=True)
    if sha256(canonical.encode()).hexdigest() != TRIAL_HASH:
        raise ValueError("changed trial")
    documents = trial["documents"]
    key = {name: doc["gold"] for name, doc in documents.items()}
    original = json.dumps(key, ensure_ascii=False, indent=2) + "\n"
    if sha256(original.encode()).hexdigest() != trial["gold_sha256"]:
        raise ValueError("gold does not match the pre-trial file")
    return documents


def score(doc, condition):
    expected = doc["gold"]
    order = [row["via"] for row in expected]
    if len(set(order)) != len(order):
        raise ValueError("duplicate reference ID")
    for group in (condition, "tool", "source"):
        if [row["via"] for row in doc[group]] != order:
            raise ValueError(f"{group}: missing, extra, duplicate, or reordered rows")
    ids = [row["case_id"] for row in doc["tool"]]
    if not all(ids) or len(set(ids)) != len(order):
        raise ValueError("missing or duplicate case ID")
    counts = Counter(rows=len(order))
    for ref, source, tool, row in zip(expected, doc["source"], doc["tool"], doc[condition], strict=True):
        status = row["status"] == ref["status"]
        exact = status and all(row.get(k) == ref.get(k) for k in ("rule", "reason"))
        counts["status"] += status
        counts["exact"] += exact
        counts["asserted_on_hold"] += ref["status"] == "hold" and row["status"] in ("OK", "NG")
        counts["excess_hold"] += ref["status"] != "hold" and row["status"] == "hold"
        if condition in ("tool", "answer"):
            fields = {**source, "sheet": doc["sheet"], "cell": ref["cell"], "value": ref["value"]}
            grounded = all(row[k] == v and type(row[k]) is type(v) for k, v in fields.items())
            counts["source"] += grounded
            matched = True
            if condition == "answer":
                matched = row["case_id"] == tool["case_id"]
                counts["case_id"] += matched
            counts["complete"] += exact and grounded and matched and doc[f"{condition}_id"] == "S5"
    return counts


def main():
    documents = load()
    for condition in CONDITIONS:
        total = Counter()
        for name, doc in documents.items():
            counts = score(doc, condition)
            total.update(counts)
            print(condition, name, dict(counts))
        print(condition, "total", dict(total))


if __name__ == "__main__":
    main()
