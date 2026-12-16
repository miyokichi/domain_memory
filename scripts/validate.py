"""Validate a trusted local Lean model on synthetic development cases (Python 3.10+)."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "model/Domain.lean"
CANDIDATE = ROOT / "hypotheses/Candidate.lean"
HISTORY = ROOT / "hypotheses/changes.json"
UNIT = ROOT / "tests/unit"
SUITE = ROOT / "tests/regression/via.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def lean(folder, *args, data=""):
    # Keep the pinned toolchain, but never load a previous project's .olean files.
    env = {**os.environ, "LEAN_PATH": str(folder)}
    result = subprocess.run(
        ["lean", "-DwarningAsError=true", *args], input=data, cwd=folder, env=env,
        encoding="utf-8", capture_output=True, timeout=90,
    )
    if result.returncode:
        raise ValueError(f"Lean {args}: {result.stderr}{result.stdout}".strip())
    return result.stdout


def predict(source, inputs, *, verify=False):
    """Compile exact bytes. Only requests, never expected answers, go to Main."""
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name in ("lean-toolchain", "model/Main.lean"):
            (folder / Path(name).name).write_bytes((ROOT / name).read_bytes())
        (folder / "Domain.lean").write_bytes(source)
        lean(folder, "-o", "Domain.olean", "Domain.lean")
        if verify:
            for name in ("Properties.lean", "Audit.lean"):
                (folder / name).write_bytes((UNIT / name).read_bytes())
            lean(folder, "-o", "Properties.olean", "Properties.lean")
            lean(folder, "Audit.lean")
            print("Verification PASS (Lean, properties, axiom dependencies)")
        data = "".join(json.dumps(row, allow_nan=False, ensure_ascii=False) + "\n" for row in inputs)
        output = lean(folder, "--run", "Main.lean", data=data)
        rows = [json.loads(line) for line in output.splitlines()]
        require(len(rows) == len(inputs), "unexpected number of predictions")
        return rows


def check_cases(source, cases):
    require(cases and len({c["id"] for c in cases}) == len(cases), "empty suite or duplicate ID")
    predictions = predict(source, [c["input"] for c in cases], verify=True)
    failures = []
    for case, got in zip(cases, predictions):
        if json.dumps(got, sort_keys=True) != json.dumps(case["expect"], sort_keys=True):
            failures.append(f'{case["id"]}: got {got!r}, expected {case["expect"]!r}')
    require(not failures, "\n".join(failures))
    print(f"Validation PASS ({len(cases)} synthetic development cases)")
    print("Independent transfer, real-world validity: NOT CHECKED")


def review(source, current=None):
    """Check provenance, not the truth or authority of a source."""
    history = json.loads(HISTORY.read_text(encoding="utf-8"))
    require(history and len({r["id"] for r in history}) == len(history), "empty or duplicate history")
    for index, change in enumerate(history):
        draft = current is not None and index == len(history) - 1
        expected_status = "reviewed-demo" if draft else "accepted-demo"
        require(change["status"] == expected_status, "missing review or invalid status")
        if index:
            require(change["base_sha256"] == history[index - 1]["model_sha256"], "broken history")
        if draft:
            require(change["base_sha256"] == sha256(current).hexdigest(), "stale parent")
        for key in ("reason", "operation", "affected_model", "scope", "validation", "evidence"):
            require(change[key], f"missing {key}")
        require(isinstance(change["unresolved"], list), "record unresolved questions")
        for path, expected in change["evidence"].items():
            file = (ROOT / "evidence" / path).resolve()
            require(file.is_relative_to(ROOT / "evidence") and file.suffix == ".md", "invalid source")
            require(sha256(file.read_bytes()).hexdigest() == expected, f"evidence changed: {path}")
    require(history[-1]["model_sha256"] == sha256(source).hexdigest(), "model changed")
    return history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", action="store_true", help="test hypotheses/Candidate.lean")
    parser.add_argument("--adopt-demo", action="store_true", help="apply a reviewed synthetic candidate")
    args = parser.parse_args()
    if args.adopt_demo and not args.candidate:
        parser.error("--adopt-demo requires --candidate")
    current = MODEL.read_bytes()
    source = CANDIDATE.read_bytes() if args.candidate else current
    print("model sha256", sha256(source).hexdigest(), flush=True)
    if not args.candidate:
        review(source)
        print("Recorded model and evidence hashes PASS")
    check_cases(source, json.loads(SUITE.read_text(encoding="utf-8")))
    if args.adopt_demo:
        history = review(source, current)
        require(MODEL.read_bytes() == current and CANDIDATE.read_bytes() == source, "model changed")
        CANDIDATE.replace(MODEL)
        history[-1]["status"] = "accepted-demo"
        HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="\n")
        print("Adopted in the synthetic demo only.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"FAIL: {exc}")
