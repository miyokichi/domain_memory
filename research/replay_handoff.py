"""Separate-process historical replay and optional B5 freshness check."""
import argparse
import json
from pathlib import Path
import sys

from handoff import CONFLICTS, make_packet, replay
from semantic_transfer import canonical

INVALID = (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError)


def read(path):
    def unique(pairs):
        row = dict(pairs)
        if len(row) != len(pairs):
            raise ValueError("duplicate JSON key")
        return row

    def reject(number):
        raise ValueError(f"invalid JSON number {number}")

    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                      parse_constant=reject)


def decision(result, reason, **detail):
    return dict(result=result, reason=reason, can_publish=False, can_select=False, can_decide=False,
                can_shadow_eligibility=result == "shadow_only", **detail)


def assess(packet, current, runtime, operation="shadow", flags=()):
    """The caller supplies both the current evidence and an independently pinned head."""
    if operation != "shadow":
        return decision("forbidden_operation", "only eligibility comparison may be prepared")
    try:
        old = replay(packet)
        if current is None or runtime is None:
            return decision("current_unavailable", "independent current evidence and runtime required")
        if (canonical(runtime["context"]) != canonical(old["archive"]["context"])
                or canonical(current["context"]) != canonical(runtime["context"])):
            return decision("context_mismatch", "different parent, lineage, scope, axes or definitions")
        now = make_packet(current)["body"]
        if runtime["snapshot_id"] != now["snapshot_id"]:
            return decision("stale", "current evidence does not match the pinned head")
        revoked = now["withdrawals"] + runtime["withdrawals"]
        for event in revoked:
            if old["candidate_id"] and event["candidate_id"] == old["candidate_id"]:
                return decision("withdrawn", "candidate withdrawn in this branch", withdrawal=event)
        analysis = now["analysis"]
        if old["candidate_id"] and analysis["action"] in CONFLICTS:
            # A caller may have only the current cumulative B4 evidence. Even
            # without intermediate frames, find proof against this exact table.
            table, = old["analysis"]["tables"]
            rejected = analysis["rejected"].get(table)
            if rejected:
                return decision("withdrawn", "current evidence contradicts the archived table",
                                withdrawal=dict(candidate_id=old["candidate_id"],
                                                confirmation_ids=rejected, step=None))
        flags = set(flags).union(runtime.get("flags", []))
        if analysis["action"] in CONFLICTS | {"search_limit"} or flags - {"selection_policy_missing"}:
            return decision("blocked", "unresolved conflict, dependency or incomplete search")
        if old["snapshot_id"] != now["snapshot_id"]:
            return decision("stale", "evidence changed, regenerate from the current snapshot")
        if not now["candidate_id"] or not now["complete"]:
            return decision("investigate", "no unique fully enumerated candidate")
        return decision("shadow_only", "synthetic eligibility comparison only",
                        candidate_id=now["candidate_id"], snapshot_id=now["snapshot_id"],
                        selection_policy_missing=bool(analysis.get("selection_policy_missing")
                                                      or "selection_policy_missing" in flags))
    except INVALID as error:
        return decision("invalid_packet", str(error))


def restore(path, current=None, runtime=None, operation="shadow"):
    try:
        packet = read(path)
        body = replay(packet)
        if current is None and runtime is None and operation == "shadow":
            return decision("history_only", "historical replay only", snapshot_id=body["snapshot_id"],
                            candidate_id=body["candidate_id"], remaining=body["remaining"],
                            mapping=body["mapping"], withdrawals=body["withdrawals"])
        if operation != "shadow" or current is None or runtime is None:
            return assess(packet, None, None, operation)
        if len({p.resolve() for p in (path, current, runtime)}) != 3:
            return decision("current_unavailable", "separate inputs required")
        try:
            return assess(packet, read(current), read(runtime), operation)
        except OSError:
            return decision("current_unavailable", "cannot open current evidence")
    except (OSError, *INVALID) as error:
        return decision("invalid_packet", str(error))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("--current", type=Path, help="Caller-supplied current evidence archive")
    parser.add_argument("--runtime", type=Path, help="Caller-supplied parent, branch and pinned head")
    parser.add_argument("--operation", default="shadow")
    args = parser.parse_args()
    result = restore(args.packet, args.current, args.runtime, args.operation)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["result"] in ("history_only", "shadow_only") else 1)
