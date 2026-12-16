"""Score the sealed *synthetic* comparison. Never import or call the predictor here."""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "experiments/via"
ARMS = ("current", "notes", "model")
KEY_HASH = "a950e1267f296627ccd629cf218e857652dd05c945c05af02eb75a1eb3376938"
SEAL_HASH = "093fd9aace79c258ebed5ba4df61e208d1eb705a89b8ccc96c0f44c4cc6defbc"


def checked_bytes(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"digest mismatch: {path.name}")
    return data


def score(expected, predictions):
    ids = [row["id"] for row in expected]
    if not ids or len(set(ids)) != len(ids) or ids != [row["id"] for row in predictions]:
        raise ValueError("missing, duplicate, or out-of-order rows")
    result = dict(total=len(ids), status=0, exact=0, decidable=0, evidence=0,
                  holds=0, reason=0, false_assertions=0, errors=[])
    for gold, row in zip(expected, predictions):
        if set(row) != set(gold) | {"input"} or row["status"] not in ("OK", "NG", "hold"):
            raise ValueError(f"invalid prediction: {gold['id']}")
        actual = {k: row[k] for k in gold}
        exact = json.dumps(actual, sort_keys=True) == json.dumps(gold, sort_keys=True)
        result["status"] += row["status"] == gold["status"]
        result["exact"] += exact
        if gold["status"] == "hold":
            result["holds"] += 1
            result["reason"] += row["status"] == "hold" and row["reason"] == gold["reason"]
            result["false_assertions"] += row["status"] != "hold"
        else:
            result["decidable"] += 1
            result["evidence"] += (row["status"] != "hold" and
                                   all(row[k] == gold[k] for k in ("source", "nm", "rule")))
        if not exact:
            result["errors"].append(gold["id"])
    return result


def main():
    lock = json.loads(checked_bytes(PILOT / "seal.json", SEAL_HASH))
    checked_bytes(ROOT / "tests/transfer/C.md", lock["document"])
    checked_bytes(PILOT / "task.md", lock["task"])
    fixed = {arm: json.loads(checked_bytes(PILOT / f"predictions/{arm}.json", lock[arm]))
             for arm in ARMS}
    gold = json.loads(checked_bytes(ROOT / "tests/transfer/expected.json", KEY_HASH))
    print("Synthetic comparison using Stage 3", lock["version"][:7], "(development only)")
    for arm in ARMS:
        print(arm, json.dumps(score(gold, fixed[arm]), ensure_ascii=False))


if __name__ == "__main__":
    main()
