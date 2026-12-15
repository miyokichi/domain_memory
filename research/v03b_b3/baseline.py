"""Diagnostic baseline only. Reads frozen definitions and new notes. No model or keys."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def predict():
    defs = load("fixtures/frozen_definitions.json")
    rows = []
    for o in load("inputs/transfer.json")["items"]:
        for d in defs["definitions"]:
            hits = [s for s in d["vocabulary"] if s in o["text"]]
            out = dict(obs=o["obs"], attribute=d["temporary_id"], status="unknown",
                       value=None, ref=None, span=None, reason="zero_or_multiple_matches")
            if len(hits) == 1:
                value = hits[0]
                a = o["text"].index(value)
                out.update(status="known", value=value, ref=o["ref"],
                           span=[a, a+len(value), value], reason="single_literal_match")
            rows.append(out)
    return {"version": defs["version"], "rows": rows}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python baseline.py baseline_predictions.json")
    with Path(sys.argv[1]).open("x", encoding="utf-8") as f:
        json.dump(predict(), f, ensure_ascii=False, indent=2)
