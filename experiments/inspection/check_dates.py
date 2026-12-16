"""Replay two trusted synthetic models, then score the frozen predictions."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from scripts.validate import predict, require, same_json


REVISIONS = {
    "S6": "a28887e127452b4decab3d7f8aff4f32a391ce69",
    "S7": "c1ffd4084a70baaae599235d478a891435b71441",
}
FROZEN = {
    "inputs": "50168948fc4e6e8aa8cf232a80e8a02aa4b2ae3ea3ffb87baf8e9a29d945557f",
    "gold": "10b8699ee739422cf61db2d8a3ca526b1f2754329016b4e3de54e216700800cf",
    "predictions": "9a7fba5a7ab454943e2b2d508c21019e7359d687ddd26abe8c44884a66f7749c",
}


def replay(inputs, saved):
    history = json.loads((ROOT / "hypotheses/changes.json").read_bytes())
    dates = ("2026-12-31", "2027-01-01", "2027-01-31", "2027-02-01",
             "2027-02-14", "2027-02-15", "2027-03-04")
    matrix = [dict(inspection_date=d, category=c, via=v, measured_diameter_nm=n)
              for d in dates for c in ("V-A", "V-B", "V-C", None)
              for v in ("P7", "W3") for n in (None, 0, *range(200, 225))]
    probes = {}
    for stage, revision in REVISIONS.items():
        source = subprocess.check_output(
            ["git", "cat-file", "blob", f"{revision}:model/Domain.lean"], cwd=ROOT)
        accepted = [r["model_sha256"] for r in history
                    if r["id"] == stage and r["status"] == "accepted-demo"]
        require(accepted == [sha256(source).hexdigest()], f"{stage}: model digest mismatch")
        all_rows = predict(source, inputs + matrix)
        rows, probes[stage] = all_rows[:len(inputs)], all_rows[len(inputs):]
        # Domain.run returns the measured value only on decisions. The saved
        # records use the input ID and explicit nulls for absent fields.
        got = []
        for item, row in zip(inputs, rows, strict=True):
            if row["status"] != "hold":
                require(same_json(row["measured_diameter_nm"], item["measured_diameter_nm"]),
                        f"{stage}: measurement mismatch for {item['via']}")
            got.append(dict(via=item["via"], status=row["status"],
                            rule=row.get("rule"), reason=row.get("reason")))
        require(same_json(got, saved[stage]), f"{stage}: replay mismatch")
        print(stage, "accepted SHA-256 and replay PASS", accepted[0])
    changes = 0
    for item, prior, updated in zip(matrix, probes["S6"], probes["S7"], strict=True):
        if item["category"] == "V-B" and "2027-02-01" <= item["inspection_date"] < "2027-02-15":
            require(prior != updated and updated == {"status": "hold", "reason": "rule_withdrawn"},
                    f"wrong withdrawal: {item}")
            changes += 1
        else:
            require(same_json(prior, updated), f"unexpected regression: {item}")
    print("Scope", len(matrix), "changed", changes, "unchanged", len(matrix) - changes)


def score(predictions, expected):
    status = exact = over = abstain = 0
    for got, ref in zip(predictions, expected, strict=True):
        status += got["status"] == ref["status"]
        exact += got == ref
        over += got["status"] != "hold" and ref["status"] == "hold"
        abstain += got["status"] == "hold" and ref["status"] != "hold"
    return status, exact, over, abstain


def main():
    data = json.loads((HERE / "dated.json").read_bytes())
    for key, digest in FROZEN.items():
        # Recreate the original input and gold bytes. Predictions were
        # collected with different whitespace, so hash the combined JSON.
        options = {"sort_keys": True} if key == "predictions" else {"indent": 2}
        text = json.dumps(data[key], ensure_ascii=False, **options)
        if key != "predictions":
            text += "\n"
        require(sha256(text.encode()).hexdigest() == digest, f"{key}: frozen data changed")
    inputs, gold, saved = data["inputs"], data["gold"], data["predictions"]
    ids = [r["via"] for r in inputs]
    require(len(ids) == len(set(ids)) == 22, "unexpected suite size or duplicate ID")
    for rows in [*gold.values(), *saved.values()]:
        require([r["via"] for r in rows] == ids, "missing, duplicate or misordered IDs")
    replay(inputs, saved)
    print("gold prediction status exact overassertion unnecessary_hold")
    for stage, names in [("S6", ["current", "notes6", "S6"]),
                         ("S7", ["current", "notes7", "S7", "notes6", "S6"])]:
        for name in names:
            print(stage, name, *score(saved[name], gold[stage]))
    for label, before, after in [("gold", gold["S6"], gold["S7"]),
                                 ("notes", saved["notes6"], saved["notes7"]),
                                 ("Lean", saved["S6"], saved["S7"])]:
        print(label, "changed", [a["via"] for a, b in zip(before, after, strict=True) if a != b])


if __name__ == "__main__":
    main()
