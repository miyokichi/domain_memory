"""Score only after extraction exits. The expected labels are for this lab only."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def index(payload):
    out = {}
    for row in payload["rows"]:
        key = (row["obs"], row["attribute"])
        if key in out:
            raise ValueError(f"duplicate {key}")
        out[key] = row
    return out


def score(pred):
    gold = load(ROOT / "scoring" / "expected.json")
    if pred["version"] != gold["version"]:
        raise ValueError("definition version mismatch")
    expected, got = index(gold), index(pred)
    if got.keys() != expected.keys():
        raise ValueError("missing or unexpected observation/attribute")
    fields = ("status", "value", "ref", "span")
    metrics = {s: [0, 0] for s in ("known", "novel", "unknown")}
    failures = []
    unsupported = missed = 0
    per_obs = {}
    for k, target in expected.items():
        row = got[k]
        state = target["status"]
        if row["status"] not in metrics or not all(f in row for f in fields):
            raise ValueError(f"invalid row {k}")
        diff = [f for f in fields if row[f] != target[f]]
        if row["status"] == "unknown":
            if not isinstance(row.get("reason"), str) or not row["reason"].strip():
                diff.append("reason")
            if any(row[f] is not None for f in ("value", "ref", "span")):
                diff.append("unknown_payload")
        else:
            s = row["span"]
            if not (isinstance(s, list) and len(s) == 3
                    and all(type(n) is int for n in s[:2]) and 0 <= s[0] < s[1]):
                diff.append("span_format")
        if diff:
            failures.append({"obs": k[0], "attribute": k[1], "fields": diff})
        metrics[state][1] += 1
        metrics[state][0] += int(not diff)
        unsupported += int(state == "unknown" and row["status"] != "unknown")
        missed += int(state != "unknown" and row["status"] == "unknown")
        per_obs[k[0]] = per_obs.get(k[0], True) and not diff
    return {"fully_correct_attributes": [len(got)-len(failures), len(got)],
            "fully_correct_observations": [sum(per_obs.values()), len(per_obs)],
            "by_expected_state": metrics,
            "assertions_on_unknown": unsupported, "missed_evidence": missed,
            "failures": failures}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python score.py predictions.json")
    result = score(load(sys.argv[1]))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(result["failures"])))
