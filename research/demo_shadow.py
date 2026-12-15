"""C1-C3 synthetic eligibility predictions. Run scoring in a later process."""
import argparse
import json
from pathlib import Path

from replay_handoff import INVALID, read
from semantic_proposal import nonempty, require
from semantic_transfer import digest
from shadow_context import B5, BRANCHES, ROOT, SPEC, exclusions, load
from shadow_eligibility import predict, project

INPUTS = ROOT / "v03c_start/inputs/paired.json"
OUTPUT = ROOT / "results/v03c"
VERSION = "shadow.1"
SIZE = 20


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
        f.write("\n")


def current_eligibility(view, q, delta):
    # v4 has no per-observation eligibility API for either input format.
    # A selected cell or a threshold verdict cannot fill this slot.
    return dict(available=False, reason="unsupported_metric", value=None)


def evaluate(tables, pairs):
    predictions, audit = [], []
    for branch, table in tables.items():
        for view in ("Q0", "Q1"):
            context = table if view == "Q1" else {"domain": table["domain"], "unit": table["unit"]}
            for pair in pairs:
                q = project(pair["q0"])
                delta = pair.get("q1_delta") if view == "Q1" else None
                key = dict(branch=branch, view=view, id=q["id"])
                trace = dict(key, q0=q, current=current_eligibility(view, q, delta))
                if view == "Q1":
                    trace.update(delta=delta)
                try:
                    # If projection dropped anything the delta cannot bind the original parent.
                    bound = {} if view == "Q1" and q != pair["q0"] else delta
                    row, trace["mapping_index"] = predict(context, q, bound)
                    if row["note"] is not None:
                        trace["ref"] = digest(row["note"])
                except Exception as exc:
                    # Never turn a failed validator into a correct abstention.
                    trace["failure"] = dict(type=type(exc).__name__, message=str(exc))
                    row = dict(result="error", reason=type(exc).__name__, source=q["reference"],
                               state=None, note=None)
                predictions.append(dict(row, **key))
                audit.append(trace)
    return predictions, audit


def generate(out, current_root=B5, inputs=INPUTS):
    out.mkdir(parents=True, exist_ok=False)
    gates = dict(valid=False, missing_rows=SIZE * 2 * len(BRANCHES))

    def stop(reason):
        save(out / "gate_results.json", dict(gates, reason=reason))
        return False

    def checkpoint(stage):
        gates[stage] = {}
        tables = {}
        for b in (*BRANCHES, "T16"):
            record, table = load(b, current_root=current_root)
            gates[stage][b] = record
            if table is not None:
                tables[b] = table
        return tables

    tables = checkpoint("freeze")
    if tuple(tables) != BRANCHES or gates["freeze"]["T16"]["result"] != "withdrawn":
        return stop("ineligible branch or unverified withdrawal")
    try:
        gates["excluded"] = exclusions(current_root=current_root)
        spec = read(SPEC)
        require(all(g["spec_sha256"] == digest(spec) for g in gates["freeze"].values()),
                "configuration changed")
        manifest = dict(evaluator=VERSION, mode=spec["mode"], branches=list(BRANCHES),
                        observations=SIZE, assumptions=spec["basis"], axes=spec["axes"],
                        measurement_unit=spec["measurement_unit"], spec_sha256=digest(spec),
                        candidates={b: gates["freeze"][b] for b in BRANCHES})
        raw = read(inputs)
        pairs = sorted(raw, key=lambda p: p["q0"]["id"])
        ids = [p["q0"]["id"] for p in pairs]
        require(all(map(nonempty, ids)) and len(set(ids)) == len(ids) == SIZE, "duplicate or missing ids")
        manifest.update(input_sha256=digest(raw), ids=ids)
        checkpoint("start")
        if gates["start"] != gates["freeze"]:
            return stop("evidence changed before execution")
        predictions, audit = evaluate(tables, pairs)
        manifest.update(predictions_sha256=digest(predictions), audit_sha256=digest(audit))
        checkpoint("finish")
        if gates["finish"] != gates["freeze"] or digest(read(inputs)) != manifest["input_sha256"]:
            return stop("evidence or input changed during execution")
    except (OSError, *INVALID) as exc:
        return stop(str(exc))
    gates.update(valid=True, missing_rows=0)
    save(out / "gate_results.json", gates)
    save(out / "audit.json", audit)
    save(out / "predictions.json", predictions)
    save(out / "manifest.json", dict(manifest, gates_sha256=digest(gates)))
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--current-root", type=Path, default=B5)
    args = parser.parse_args()
    success = generate(args.output, args.current_root)
    print(args.output / ("manifest.json" if success else "gate_results.json"))
    raise SystemExit(0 if success else 1)
