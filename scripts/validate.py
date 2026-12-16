"""Validate a trusted local Lean model on synthetic development cases (Python 3.10+)."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory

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
    # The Windows launcher and the host can resolve different default home directories.
    home = Path.home() / ".elan"
    if home.is_dir():
        env.setdefault("ELAN_HOME", str(home))
    result = subprocess.run(
        ["lean", "-DwarningAsError=true", *args], input=data, cwd=folder, env=env,
        encoding="utf-8", capture_output=True, timeout=90,
    )
    if result.returncode:
        raise ValueError(f"Lean {args}: {result.stderr}{result.stdout}".strip())
    return result.stdout


def predict(source, inputs, *, verify=False, runner=None):
    """Compile exact bytes. Only requests, never expected answers, go to Main."""
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "lean-toolchain").write_bytes((ROOT / "lean-toolchain").read_bytes())
        if runner is None:
            runner = (ROOT / "model/Main.lean").read_bytes()
        (folder / "Main.lean").write_bytes(runner)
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


def same_json(left, right):
    # In Python, True == 1 and 207.0 == 207, but these are distinct input representations.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def check_cases(source, cases):
    require(cases and len({c["id"] for c in cases}) == len(cases), "empty suite or duplicate ID")
    predictions = predict(source, [c["input"] for c in cases], verify=True)
    failures = []
    for case, got in zip(cases, predictions):
        if not same_json(got, case["expect"]):
            failures.append(f'{case["id"]}: got {got!r}, expected {case["expect"]!r}')
    require(not failures, "\n".join(failures))
    print(f"Validation PASS ({len(cases)} synthetic development cases)")
    print("Independent transfer, real-world validity: NOT CHECKED")


def check_regression(previous, cases, reasons):
    """An expected change must be named explicitly, never hidden by dropping its input."""
    by_id = {case["id"]: case for case in cases}
    changed = set()
    for old in previous:
        key = old["id"]
        require(key in by_id, f"missing regression case: {key}")
        new = by_id[key]
        require(same_json(old["input"], new["input"]), f"changed regression input: {key}")
        if not same_json(old["expect"], new["expect"]):
            changed.add(key)
    require(isinstance(reasons, dict) and set(reasons) == changed
            and all(isinstance(r, str) and r.strip() for r in reasons.values()),
            f"document expected changes for exactly these cases: {sorted(changed)}")


def review(source, current=None):
    """Check provenance, not the truth or authority of a source."""
    history = json.loads(HISTORY.read_text(encoding="utf-8"))
    if current is None and history and history[-1]["status"] in ("reviewed-demo", "proposed"):
        # A pending or failed draft is never part of the live evidence chain.
        history = history[:-1]
    require(history and len({r["id"] for r in history}) == len(history), "empty or duplicate history")
    for index, change in enumerate(history):
        draft = current is not None and index == len(history) - 1
        expected_status = "reviewed-demo" if draft else "accepted-demo"
        require(change["status"] == expected_status, "missing review or invalid status")
        if index:
            require(change["base_sha256"] == history[index - 1]["model_sha256"], "broken history")
        if draft:
            require(change["base_sha256"] == sha256(current).hexdigest(), "stale parent")
        for key in ("reason", "operation", "affected_model", "scope"):
            require(isinstance(change[key], str) and change[key].strip(), f"missing {key}")
        require(isinstance(change["validation"], list) and change["validation"]
                and all(isinstance(s, str) and s.strip() for s in change["validation"]), "missing validation")
        require(isinstance(change["evidence"], dict) and change["evidence"], "missing evidence")
        require(isinstance(change["unresolved"], list), "record unresolved questions")
        for path, expected in change["evidence"].items():
            file = (ROOT / "evidence" / path).resolve()
            require(file.is_relative_to(ROOT / "evidence") and file.suffix == ".md", "invalid source")
            require(sha256(file.read_bytes()).hexdigest() == expected, f"evidence changed: {path}")
    require(history[-1]["model_sha256"] == sha256(source).hexdigest(), "model changed")
    return history


def adopt(source, current, cases):
    history = review(source, current)
    change = history[-1]
    parent = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(parent == change["before"], "review is not for this Git revision")
    committed = json.loads(subprocess.check_output(
        ["git", "cat-file", "blob", f"{parent}:hypotheses/changes.json"], cwd=ROOT))
    if committed and committed[-1]["status"] in ("proposed", "reviewed-demo"):
        committed = committed[:-1]
    require(same_json(committed, history[:-1]), "accepted history changed")
    previous = subprocess.check_output(
        ["git", "cat-file", "blob", f"{parent}:tests/regression/via.json"], cwd=ROOT)
    check_regression(json.loads(previous), cases, change.get("expected_changes", {}))
    change["status"] = "accepted-demo"
    # Prepare both files before replacing either. Restore the draft on a failed second write.
    # A file created under a private temporary directory can keep a restrictive
    # Windows ACL after replace(). Stage the public history beside its target.
    with NamedTemporaryFile(dir=HISTORY.parent, delete=False) as pending:
        next_history = Path(pending.name)
    try:
        next_history.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8", newline="\n")
        with NamedTemporaryFile(dir=MODEL.parent, delete=False) as pending:
            backup = Path(pending.name)
        try:
            backup.write_bytes(current)
            require(MODEL.read_bytes() == current and CANDIDATE.read_bytes() == source, "model changed")
            CANDIDATE.replace(MODEL)
            try:
                next_history.replace(HISTORY)
            except OSError:
                MODEL.replace(CANDIDATE)
                backup.replace(MODEL)
                raise
        finally:
            backup.unlink(missing_ok=True)
    finally:
        next_history.unlink(missing_ok=True)
    print("Adopted in the synthetic demo only.")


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
    cases = json.loads(SUITE.read_text(encoding="utf-8"))
    check_cases(source, cases)
    if args.adopt_demo:
        adopt(source, current, cases)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.SubprocessError) as exc:
        sys.exit(f"FAIL: {exc}")
