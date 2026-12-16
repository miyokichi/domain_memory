"""Replay only the pinned synthetic pilot. Requires its local Git history."""
from collections import Counter
from hashlib import sha256
import json
import subprocess
from time import perf_counter

from validate import ROOT, predict, require

VERSIONS = {
    "S1": "402e4f9b96e9ed6e33828ad55757b4348fca8ebf",
    "S2": "2a886075b2d82e71983033579bf330ff7df8efd0",
    "S3": "4e41d858c1b839df6d8d6a8e47770e6ad70d0193",
    "S5": "0172249b7e388ddcea2d2b6b7c8dca21d560366c",
}


def snapshot(stage, path):
    return subprocess.check_output(
        ["git", "cat-file", "blob", f"{VERSIONS[stage]}:{path}"], cwd=ROOT)


def check_scope(inputs, before, after):
    counts = Counter()
    for request, old, new in zip(inputs, before, after, strict=True):
        n = request["measured_diameter_nm"]
        if request["category"] != "V-B" or n == 0:
            require(old == new, f"unexpected scope change: {request}")
        else:
            require(old["measured_diameter_nm"] == new["measured_diameter_nm"] == n,
                    f"wrong measurement: {request}")
            require(old["rule"] == "LAB-7 第1版 §2" and new["rule"] == "LAB-7 第1版 §3",
                    f"wrong rule: {request}")
            require((old["status"] != new["status"]) == (207 <= n < 215),
                    f"unexpected decision change: {request}")
        counts["same" if old == new else "rule_only" if old["status"] == new["status"]
               else "decision"] += 1
    print("S3 -> S5 scope", dict(counts))


def main():
    history = json.loads(snapshot("S5", "hypotheses/changes.json"))
    cases = json.loads(snapshot("S5", "tests/regression/via.json"))
    matrix = [dict(via=name, category=category, measured_diameter_nm=n, design_diameter_nm=design)
              for category in ("V-A", "V-B", "V-X", None) for n in range(301)
              for name, design in (("I", 300), ("II", 50))]
    runs = {}
    print(f"Retrospective comparison on {len(cases)} synthetic cases using S5 expectations")
    for change in history:
        stage = change["id"]
        source = snapshot(stage, "model/Domain.lean")
        require(sha256(source).hexdigest() == change["model_sha256"], "model hash mismatch")
        requests = [case["input"] for case in cases]
        if stage in ("S3", "S5"):
            requests += matrix
        start = perf_counter()
        output = predict(source, requests, runner=(ROOT / "tests/regression/Probe.lean").read_bytes())
        rows, runs[stage] = output[:len(cases)], output[len(cases):]
        status = sum(row.get("status") == case["expect"]["status"] for row, case in zip(rows, cases))
        exact = sum(row == case["expect"] for row, case in zip(rows, cases))
        errors = [case["id"] for case, row in zip(cases, rows) if "error" in row]
        print(f"{stage}: status={status}, exact={exact}, errors={errors}, time={perf_counter()-start:.2f}s")
        if stage == "S5":
            require(exact == len(cases), "S5 replay failed")
    check_scope(matrix, runs["S3"], runs["S5"])

    # Replay the frozen inputs, without asking the learner to interpret C again.
    saved = json.loads(snapshot("S5", "experiments/via/predictions/model.json"))
    inputs = [row["input"] for row in saved]
    replay = predict(snapshot("S3", "model/Domain.lean"), inputs,
                     runner=snapshot("S3", "model/Main.lean"))
    for old, new in zip(saved, replay, strict=True):
        require((old["status"], old["rule"], old["nm"]) ==
                (new["status"], new.get("rule"), new.get("measured_diameter_nm")), old["id"])
    print(f"S3 replay PASS ({len(saved)} decisions, rule references and values)")
    # Report the impact of Q2 without replacing the original answers or their labels.
    revised = predict(snapshot("S5", "model/Domain.lean"), inputs,
                      runner=snapshot("S5", "model/Main.lean"))
    for row, old, new in zip(saved, replay, revised, strict=True):
        if old != new:
            print(f"{row['id']} after Q2: {old} -> {new}")


if __name__ == "__main__":
    main()
