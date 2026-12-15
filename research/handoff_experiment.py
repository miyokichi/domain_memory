"""Adapter for the independent synthetic B5 snapshots. No reference or scorer imports."""
from copy import deepcopy
from pathlib import Path

from handoff import make_packet
from replay_handoff import INVALID, assess, decision, read
from semantic_proposal import require
from semantic_transfer import canonical, digest


def fixture(base, name):
    path = (base / name).resolve()
    require(path.parent == base.resolve() and Path(name).name == name, "outside fixture directory")
    return read(path)


def _adapt(source, prior):
    # The independent lab records cumulative observations without probe costs.
    context = dict(source["context"], parent_version="lab-parent", series="b5-lab",
                   branch="synthetic-replay", route="fixture")
    steps = []
    for stage in [*prior, source]:
        require(canonical(stage["context"]) == canonical(source["context"]), "different prior context")
        steps.append({key: [r["id"] for r in stage[key]] for key in ("observations", "confirmations")})
    archive = dict(context=context, steps=steps, probes=[], observations=source["observations"],
                   confirmations=source["confirmations"])
    body = make_packet(archive)["body"]
    result = body["analysis"]
    # In the absence of probes B4 calls a disagreement 'seek_new_source'.
    action = "inspect_disagreement" if result["action"] == "seek_new_source" else result["action"]
    require(source["action"] == action and sorted(source["tables"]) == result["tables"],
            "fixture B4 result mismatch")
    return archive, body


def _prior(base, source):
    # Only the independent fixture driver knows this stage naming convention.
    depth = 3 if source["step"] == "2-repeat" else source["step"]
    require(type(depth) is int and 0 <= depth <= 3, "invalid stage")
    return [fixture(base, f"s{i}.json") for i in range(depth)]


def _run(base, case):
    archive = fixture(base, case["archive"])
    source, _ = _adapt(deepcopy(archive), _prior(base, archive))
    packet = make_packet(source)
    runtime = deepcopy(archive["context"])
    current = fixture(base, case["current"]) if case["current"] else None
    for edit in case.get("mutations", []):
        target = dict(archive=archive, current=current, runtime=runtime, packet=packet)[edit["target"]]
        for key in edit["path"][:-1]:
            target = target[key]
        target[edit["path"][-1]] = edit["value"]
    if case.get("rehash"):
        packet["digest"] = digest(packet["body"])
    observed, _ = _adapt(archive, _prior(base, archive))
    require(canonical(source) == canonical(observed), "archived evidence replaced")
    evidence = head = None
    if current is not None:
        evidence, body = _adapt(current, _prior(base, current))
        context = dict(source["context"], **runtime)
        head = dict(context=context, snapshot_id=body["snapshot_id"], withdrawals=body["withdrawals"])
    return assess(packet, evidence, head, case.get("operation", "shadow"), case.get("flags", []))


def run_cases(base):
    rows = []
    for case in fixture(base, "cases.json"):
        try:
            result = _run(base, case)
        except INVALID as error:
            result = decision("invalid_packet", str(error))
        rows.append(dict(case=case["case"], **result))
    return rows
