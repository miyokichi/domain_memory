"""Run separately after the analyzer exits."""
from pathlib import Path
import json
import sys


def read(path):
    rows = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    result = {r["case"]: r for r in rows}
    if len(rows) != len(result):
        raise ValueError("duplicate case")
    return result


def score(path):
    gold = read(Path(__file__).resolve().parent / "scoring" / "expected.json")
    actual = read(path)
    if gold.keys() != actual.keys():
        raise ValueError("missing / extra case")
    errors = {}
    for k, expected in gold.items():
        r = actual[k]
        bad = [f for f in ("action","first") if r[f] != expected[f]]
        if not isinstance(r["tables"],list) or sorted(r["tables"]) != sorted(expected["tables"]):
            bad.append("tables")
        if bad:
            errors[k] = bad
    return {"correct":len(gold)-len(errors),"total":len(gold),"errors":errors}


if __name__ == "__main__":
    report = score(sys.argv[1])
    print(json.dumps(report,indent=2))
    raise SystemExit(int(bool(report["errors"])))
