"""B5: freeze read-only investigations. A reproducible history grants no permissions."""
from copy import deepcopy
import re

from eligibility import compare
from eligibility_evidence import join_b3
from semantic_proposal import inspect_context, nonempty, require
from semantic_transfer import canonical, digest, freeze, run_transfer

SCHEMA = "domain-memory.b5.1"
GENERATOR = "handoff.1"
CONFLICTS = {"evidence_conflict", "missing_dimension_or_conflict", "possible_set_dependency"}


def _index(rows, key="id"):
    require(isinstance(rows, list), "array required")
    index = {}
    for row in rows:
        name = row.get(key)
        require(nonempty(name) and name not in index, f"missing or duplicate {key}")
        index[name] = row
    return dict(sorted(index.items()))


def _check_context(context):
    require(set(context) == {"mode", "route", "series", "branch", "parent_version", "parent_sha256",
                             "domain", "definitions"}, "context schema")
    require(context["mode"] == "synthetic", "synthetic sources only")
    require(all(nonempty(context[k]) for k in ("series", "branch", "parent_version")),
            "missing lineage or parent")
    require(re.fullmatch("[0-9a-f]{64}", context["parent_sha256"]), "invalid parent hash")
    frozen = freeze(context["definitions"])
    domain = context["domain"]
    if domain is not None:
        require(domain["definition_version"] == frozen.version and domain["definition_sha256"] == frozen.sha256,
                "definition mismatch")
        scope = domain["scope"]
        require(all(nonempty(scope.get(k)) for k in ("rule", "revision", "purpose")), "incomplete scope")
    return frozen


def _steps(archive):
    context = archive["context"]
    require(set(archive) == {"context", "steps", "observations", "confirmations", "probes"},
            "archive schema")
    domain = context["domain"]
    indexes = {key: _index(archive[key]) for key in ("observations", "confirmations", "probes")}
    for key, index in indexes.items():
        archive[key] = list(index.values())
    history, withdrawals = [], []
    previous = None
    seen = {"observations": set(), "confirmations": set()}
    require(isinstance(archive["steps"], list) and archive["steps"], "missing history")
    for n, step in enumerate(archive["steps"]):
        require(set(step) == set(seen), "step schema")
        data = {}
        for key in seen:
            ids = step[key]
            require(isinstance(ids, list) and len(ids) == len(set(ids))
                    and seen[key] <= set(ids) <= indexes[key].keys(), "broken reference or evidence rollback")
            step[key] = sorted(ids)
            data[key] = [indexes[key][i] for i in step[key]]
            seen[key] = set(ids)
        result = compare(context["definitions"], domain, data["observations"],
                         data["confirmations"], archive["probes"])
        require(not (set(result["ignored"].values()) - {"unknown", "conditional", "excluded_observation"}),
                "unverified confirmation")
        for oid, reasons in result.get("excluded", {}).items():
            require(set(reasons.values()) <= {"unknown", "novel", "error", "outside_domain"},
                    f"invalid source or scope: {oid}")
        for c in data["confirmations"]:
            require(c["obs"] in seen["observations"], "confirmation without observation")
        snapshot = digest(dict(context=context, step=n, previous=previous, evidence=data,
                               probes=archive["probes"]))
        if history and history[-1]["action"] == "candidate_only" and result["action"] in CONFLICTS:
            table = history[-1]["tables"][0]
            withdrawals.append(dict(step=n, candidate_id=history[-1]["hypothesis_ids"][table],
                                    confirmation_ids=result["rejected"][table]))
        history.append(dict(step=n, previous=previous, snapshot_id=snapshot,
                            **{k: result[k] for k in ("action", "tables", "hypothesis_ids", "rejected",
                                                       "first", "full_plan")}))
        previous = snapshot
    require(all(seen[k] == indexes[k].keys() for k in seen), "unreferenced evidence")
    return result, history, withdrawals


def _integration(archive, frozen):
    """Replay the B3 boundary from embedded inputs, never from filesystem pointers."""
    require(set(archive) == {"context", "evidence"}, "integration schema")
    context, evidence = archive["context"], archive["evidence"]
    route = context["route"]
    if route == "original":
        archive["evidence"] = list(_index(evidence, "case_id").values())
        pairs = [inspect_context(c) for c in archive["evidence"]]
        return dict(pairs=pairs), None
    for key, index in (("items", "obs"), ("links", "ref")):
        evidence[key] = list(_index(evidence[key], index).values())
    if route == "saved_b3":
        joined = join_b3(frozen, evidence["predictions"], evidence["items"], evidence["links"])
    else:
        require(route == "bridge", "unknown route")
        for key in ("meaning", "eligibility", "proofs"):
            evidence["reviews"][key] = list(_index(evidence["reviews"][key]).values())
        evidence["probes"] = list(_index(evidence["probes"]).values())
        predictions = run_transfer(frozen, evidence["items"], evidence["links"],
                                   lambda oid: lambda prompt: evidence["responses"][oid])
        joined = join_b3(frozen, predictions, evidence["items"], evidence["links"],
                         context["domain"], evidence["reviews"], evidence["probes"])
    return joined, joined.get("comparison")


def make_packet(source):
    archive = deepcopy(source)
    context = archive["context"]
    frozen = _check_context(context)
    route = context["route"]
    if route in ("b4", "fixture"):
        analysis, history, withdrawals = _steps(archive)
        integration = None
    else:
        integration, analysis = _integration(archive, frozen)
        withdrawals = []
        if analysis is None:
            analysis = dict(action="insufficient_evidence", tables=[], hypothesis_ids={},
                            rejected={}, investigation=["不足している出典と独立確認を取得する"])
        history = [dict(step=0, previous=None, snapshot_id=digest(archive),
                        action=analysis["action"], tables=analysis["tables"],
                        hypothesis_ids=analysis["hypothesis_ids"])]
    domain = context["domain"]
    complete = bool(domain and analysis["tables"] and
                    len(analysis["tables"]) + len(analysis["rejected"]) == 2 ** len(domain["states"]))
    tables = analysis["tables"]
    single = complete and len(tables) == 1 and analysis["action"] == "candidate_only"
    candidate = analysis["hypothesis_ids"][tables[0]] if single else None
    mapping = [dict(state=state, eligible=bit == "1")
               for state, bit in zip(domain["states"], tables[0])] if single else []
    axis_context = (domain or {}).get("axis_context", {})
    axes = (domain or {}).get("axes", [])
    semantics = [dict(id=axis, unit=axis_context.get(axis, {}).get("unit"),
                      coordinate=axis_context.get(axis, {}).get("coordinate")) for axis in axes]
    body = dict(schema=SCHEMA, generator=GENERATOR, purpose="shadow_eligibility_only",
                permissions=dict(publish=False, select=False, decide=False),
                axis_context=semantics,
                archive=archive, history=history, snapshot_id=history[-1]["snapshot_id"],
                candidate_id=candidate, remaining=len(tables), complete=complete,
                mapping=mapping, analysis=analysis, integration=integration, withdrawals=withdrawals,
                assumptions=["synthetic_scope_and_source_authenticity_assumed",
                             "no_generalization_beyond_declared_states", "caller_supplies_current_evidence"])
    return dict(body=body, digest=digest(body))


def replay(packet):
    """Compare canonical JSON bytes so that true cannot stand in for 1."""
    body = packet["body"]
    require(body["schema"] == SCHEMA and packet["digest"] == digest(body), "schema or digest mismatch")
    rebuilt = make_packet(body["archive"])
    require(canonical(rebuilt) == canonical(packet), "B4 replay mismatch")
    return rebuilt["body"]
