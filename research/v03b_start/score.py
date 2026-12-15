"""Offline scorer. Run only after the extractor wrote predictions and exited."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))["cases"]


def index(cases):
    result = {r["case_id"]: r for r in cases}
    if len(cases) != len(result):
        raise ValueError("duplicate case_id")
    return result


def sources(r):
    pairs = [(e["observation_id"], e["source_cell"], e["quote"]) for e in r]
    if len(set(pairs)) != len(pairs):
        raise ValueError("duplicate evidence")
    return set(pairs)


def spans_match(prediction, required):
    slots = prediction.get("differences", [])
    if not isinstance(slots, list) or len(slots) != len(required):
        return False
    seen = set()
    for slot, expected in zip(slots, required):
        if not isinstance(slot, dict):
            return False
        key = slot.get("id")
        if not isinstance(key, str) or not key.strip() or key in seen:
            return False
        seen.add(key)
        spans = slot.get("spans")
        if spans != expected:
            return False
        for a, b, _ in spans.values():
            if type(a) is not int or type(b) is not int:
                return False
    return True


def score(predicted):
    gold = index(load(ROOT / "scoring" / "expected.json"))
    output = index(predicted)
    if set(output) != set(gold):
        raise ValueError("unexpected or missing case_id")
    counts = {"contrast": [0,0], "insufficient_context": [0,0]}
    failed = []
    problems = {}
    for cid, g in gold.items():
        p = output[cid]
        if not isinstance(p.get("sources"),list):
            raise ValueError("sources must be an array")
        kind = g["expected"]
        errors = []
        if kind != p["status"]:
            errors.append("status")
        if sources(g["required_sources"]) != sources(p["sources"]):
            errors.append("sources")
        if not spans_match(p, g["required_differences"]):
            errors.append("differences")
        match = not errors
        if errors:
            problems[cid] = errors
        counts[kind][0] += int(match)
        counts[kind][1] += 1
        if not match:
            failed.append(cid)
    return {"correct_total":len(gold)-len(failed),"total":len(gold),
            "correct_and_total_by_class":counts,"failed":failed,"problems":problems}

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python score.py predictions.json")
    report=score(load(sys.argv[1]))
    print(json.dumps(report,indent=2))
    raise SystemExit(1 if report["failed"] else 0)
