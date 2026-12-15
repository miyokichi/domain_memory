"""Rebuild synthetic B4 branches, pin separate current evidence and replay in a child process."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from handoff import make_packet
from handoff_experiment import run_cases
from handoff_report import markdown
from replay_handoff import assess, read
from semantic_proposal import require
from semantic_transfer import canonical, digest

ROOT = Path(__file__).resolve().parent
B3 = ROOT / "results/v03b/b3"
B4 = ROOT / "results/v03b/b4"
LAB = ROOT / "v03b_b4"
DATA = ROOT / "examples/v03b/b4"


def _context(route, branch, domain):
    # Explicit synthetic parent for this demonstration. Not a claim about a live database.
    model = read(ROOT / "examples/v03a/models.json")["4"]
    definitions = read(LAB / "inputs/definitions.json")
    return dict(mode="synthetic", series="domain-memory-lab", route=route, branch=branch,
                parent_version="synthetic-v4", parent_sha256=digest(model),
                domain=domain, definitions=definitions)


def integrated_sources():
    manifest = read(ROOT / "examples/v03b/b3/manifest.json")
    version = manifest["version"]
    require(Path(version).name == version, "invalid definition filename")
    snapshot = read(B3 / "definitions" / (version + ".json"))
    pinned = snapshot.pop("sha256")
    require(pinned == digest(snapshot) == manifest["definitions"]
            and canonical(snapshot) == canonical(read(LAB / "inputs/definitions.json")), "definition changed")
    items = read(ROOT / "v03b_b3/inputs/transfer.json")
    links = read(ROOT / "v03b_b3/inputs/references.json")
    require(digest(items) == manifest["transfer"] and digest(links) == manifest["references"],
            "changed B3 ledger")
    bridge = read(DATA / "bridge.json")
    return {
        "original": dict(context=_context("original", "confirmed", None),
                         evidence=read(B3.parent / "confirmed.json")["cases"]),
        "saved_b3": dict(context=_context("saved_b3", "fixed", None),
                         evidence=dict(predictions=read(B3 / "fixed/predictions.json"),
                                       items=items["items"], links=links["links"])),
        "bridge": dict(context=_context("bridge", "independent", bridge["domain"]),
                       evidence=dict(items=bridge["items"], links=bridge["links"],
                                     responses=bridge["responses"], probes=bridge["probes"],
                                     reviews=read(DATA / "bridge_reviews.json"))),
    }


def integrated():
    saved = read(B4 / "investigation.json")
    packets = {k: make_packet(v) for k, v in integrated_sources().items()}
    pairs = packets["original"]["body"]["integration"]["pairs"]
    require(canonical(pairs) == canonical(read(B3 / "confirmed.json")), "B3 investigation mismatch")
    require(canonical([{k: p[k] for k in ("case_id", "pair", "references", "missing", "next_action")}
                       for p in pairs]) == canonical(saved["original_pairs"]), "3A investigation mismatch")
    for route, key in (("saved_b3", "saved_b3"), ("bridge", "synthetic_bridge")):
        joined = dict(packets[route]["body"]["integration"])
        if route == "bridge":
            joined["domain"] = packets[route]["body"]["archive"]["context"]["domain"]
        require(canonical(joined) == canonical(saved[key]), "B3/B4 join mismatch")
    return packets


def _inputs():
    domain, observations, labels, probes = [read(LAB / "inputs" / (key + ".json"))
                                            for key in ("domain", "observations", "initial", "probes")]
    options = {p["id"]: p for p in probes}
    require(len(options) == len(probes), "duplicate probe")
    seen = set()
    for experiment in read(LAB / "experiments/scenarios.json"):
        key = experiment["case"]
        require(key.isalnum() and key not in seen, "invalid branch")
        seen.add(key)
        available = [dict(options[i], cost=experiment["costs"].get(i, options[i]["cost"]))
                     for i in experiment["available"]]
        archive = dict(context=_context("b4", key, domain), probes=available,
                       observations=observations, confirmations=list(labels), steps=[])
        for incoming in [None, *experiment["extra"]]:
            if incoming is not None:
                archive["confirmations"].append(incoming)
            archive["steps"].append({k: [r["id"] for r in archive[k]]
                                     for k in ("observations", "confirmations")})
            yield key, archive


def current_sources():
    # The experiment driver, never an archived packet, specifies each branch's final evidence.
    return {key: data for key, data in _inputs()}


def branches():
    saved = read(B4 / "investigation.json")
    expected = {s["case"]: s for s in saved["scenarios"]}
    require(len(expected) == len(saved["scenarios"]), "duplicate B4 result")
    runs = {}
    for key, archive in _inputs():
        packet = make_packet(archive)
        result = packet["body"]["analysis"]
        run = runs.setdefault(key, [])
        step = expected[key]["history"][len(run)]
        for field in ("action", "tables", "hypothesis_ids", "first", "full_plan"):
            require(canonical(result[field]) == canonical(step[field]), "B4 step mismatch")
        require(canonical(saved["synthetic_domain"]) == canonical(archive["context"]["domain"]),
                "B4 domain mismatch")
        run.append(packet)
    require(runs.keys() == expected.keys(), "missing branch")
    for key, packets in runs.items():
        require(len(packets) == len(expected[key]["history"]) and
                canonical(packets[-1]["body"]["analysis"]) == canonical(expected[key]["result"]),
                "B4 result mismatch")
    return runs.items()


def write_once(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    if path.exists() and path.read_bytes() == data:
        return
    with path.open("xb") as stream:
        stream.write(data)


def _save(path, data):
    write_once(path, canonical(data) + "\n")


def save_branch(folder, packets, current):
    head = make_packet(current)["body"]
    runtime = dict(context=current["context"], snapshot_id=head["snapshot_id"], withdrawals=head["withdrawals"])
    _save(folder / "current.json", current)
    _save(folder / "runtime.json", runtime)
    for step, packet in enumerate(packets):
        _save(folder / f"s{step}.json", packet)
    return runtime


def _child(folder, step, check_current):
    args = [sys.executable, "-X", "utf8", str(ROOT / "replay_handoff.py"), f"s{step}.json"]
    if check_current:
        args += ["--current", "current.json", "--runtime", "runtime.json"]
    run = subprocess.run(args, cwd=folder, capture_output=True)
    require(run.returncode in (0, 1) and run.stdout, run.stderr.decode("utf-8", errors="replace"))
    return json.loads(run.stdout)


def generate(out):
    current = integrated_sources() | current_sources()
    runs = {k: [v] for k, v in integrated().items()} | dict(branches())
    summary = {}
    for key, packets in runs.items():
        folder = out / ("b4" if packets[-1]["body"]["archive"]["context"]["route"] == "b4"
                        else "integration") / key
        runtime = save_branch(folder, packets, current[key])
        checks = []
        for n, packet in enumerate(packets):
            verdict = assess(packet, current[key], runtime)
            if packet["body"]["candidate_id"] or n == len(packets) - 1:
                require(_child(folder, n, True) == verdict, "cross-process decision mismatch")
                if packet["body"]["candidate_id"]:
                    restored = _child(folder, n, False)
                    require(restored["result"] == "history_only"
                            and restored["candidate_id"] == packet["body"]["candidate_id"]
                            and restored["mapping"] == packet["body"]["mapping"], "historical replay failed")
            checks.append(verdict)
        summary[key] = checks
    _save(out / "checks.json", summary)
    _save(out / "predictions.json", run_cases(ROOT / "v03b_b5/inputs"))
    write_once(out / "report.md", markdown(runs, summary))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results/v03b/b5")
    out = parser.parse_args().output
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        summary = generate(stage)
        for file in stage.rglob("*"):
            if file.is_file():
                write_once(out / file.relative_to(stage), file.read_text(encoding="utf-8"))
    for key, checks in summary.items():
        print(key, " ".join(c["result"] for c in checks))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
