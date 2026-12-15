"""C1. Pin synthetic B5 handoffs and check independent current evidence."""
from pathlib import Path

from handoff import replay
from replay_handoff import INVALID, assess, read
from semantic_proposal import nonempty, require
from semantic_transfer import digest

ROOT = Path(__file__).resolve().parent
B5 = ROOT / "results/v03b/b5"
PARENT = ROOT / "examples/v03a/models.json"
SPEC = ROOT / "examples/v03c/synthetic.json"
BRANCHES = ("T04", "T05", "T06", "T07")


def _compatible_axes(body, spec):
    context = body["archive"]["context"]
    subjects = {d["temporary_id"]: d["subject"] for d in context["definitions"]["definitions"]}
    axes = spec["axes"]
    if set(axes) != set(context["domain"]["axes"]):
        return False
    for axis in body["axis_context"]:
        assumed = axes[axis["id"]]
        if assumed.get("subject") != subjects[axis["id"]]:
            return False
        for k in ("coordinate", "unit"):
            if not nonempty(assumed.get(k)) or axis[k] not in (None, assumed[k]):
                return False
    return nonempty(spec.get("measurement_unit"))


def check(branch, packet, current, runtime, parent, spec, operation="shadow"):
    # assess replays the whole packet, not just its digest, and rebuilds today's evidence.
    decision = assess(packet, current, runtime, operation)
    record = dict(decision, branch=branch, permitted=False, digest=packet["digest"],
                  current_sha256=digest(current), runtime_sha256=digest(runtime),
                  head=(runtime or {}).get("snapshot_id"), spec_sha256=digest(spec))
    if decision["result"] != "shadow_only":
        return record
    body = packet["body"]
    context = body["archive"]["context"]
    domain = context["domain"]
    if not (branch in BRANCHES and context["branch"] == branch
            and spec["mode"] == context["mode"] == "synthetic"
            and context["route"] == "b4" and context["series"] == "domain-memory-lab"
            and context["parent_version"] == "synthetic-v4"
            and digest(parent) == context["parent_sha256"] == spec["parent_sha256"]
            and digest(domain) == spec["domain_sha256"]
            and _compatible_axes(body, spec)
            and packet["digest"] == spec["packets"][branch]
            and decision["can_shadow_eligibility"] is True
            and all(decision[k] is False for k in ("can_publish", "can_decide", "can_select"))):
        return dict(record, result="context_mismatch", can_shadow_eligibility=False,
                    reason="unapproved synthetic context, parent, branch or permission")
    return dict(record, permitted=True, parent_version=context["parent_version"],
                parent_sha256=context["parent_sha256"], domain_sha256=digest(domain),
                definition_sha256=domain["definition_sha256"], scope_sha256=digest(domain["scope"]),
                definition_version=domain["definition_version"], bits=body["analysis"]["tables"][0])


def load(branch, b5=B5, current_root=B5, parent=PARENT, spec=SPEC):
    if branch not in (*BRANCHES, "T16"):
        raise ValueError("not a synthetic experiment branch")
    folder = current_root / "b4" / branch
    try:
        packet = read(b5 / "b4" / branch / "s2.json")
        config = read(spec)
        result = check(branch, packet, read(folder / "current.json"), read(folder / "runtime.json"),
                       read(parent)["4"], config)
        if result["permitted"]:
            body = packet["body"]
            context = body["archive"]["context"]
            table = dict(mapping=body["mapping"], domain=context["domain"],
                         definitions=context["definitions"], axes=config["axes"],
                         unit=config["measurement_unit"], note_pins=config["note_pins"])
            return result, table
        return result, None
    except (OSError, *INVALID) as exc:
        return dict(branch=branch, permitted=False, result="current_unavailable",
                    reason=str(exc)), None


def exclusions(b5=B5, current_root=B5):
    """Record why the three earlier routes never enter the denominator."""
    out = {}
    for route in ("original", "saved_b3", "bridge"):
        folder = current_root / "integration" / route
        packet = read(b5 / "integration" / route / "s0.json")
        body = replay(packet)
        status = assess(packet, read(folder / "current.json"), read(folder / "runtime.json"))
        require(body["archive"]["context"]["route"] == route and status["result"] == "investigate",
                "unexpected integration status")
        data = body["integration"]
        if route == "original":
            missing = {p["case_id"]: p["missing"] for p in data["pairs"]}
            count = len(missing)
        elif route == "saved_b3":
            missing = data["excluded"]
            count = len(missing)
        else:
            missing = dict(unanswered=body["analysis"]["unanswered"],
                           investigation=body["analysis"]["investigation"])
            count = len(data["accepted"])
        out[route] = dict(status, count=count, remaining=body["remaining"], missing=missing,
                          digest=packet["digest"])
    return out
