"""Pure Phase 3A analysis of replayed observations and independent confirmations."""
from collections import defaultdict
from copy import deepcopy
from itertools import combinations
import json


KINDS = ("candidate_for_refinement", "existing_distinction", "different_scope",
         "insufficient_evidence", "evidence_conflict", "no_contrast")


def _index(records):
    result = {}
    for record in records:
        key = record.get("id")
        if not isinstance(key, str) or not key.strip():
            raise ValueError("missing record ID")
        if key in result and result[key] != record:
            raise ValueError(f"duplicate record ID with different contents: {key}")
        result[key] = record
    return result


def _verified(observation, confirmation, proof):
    if not proof or proof.get("confirmed") is not True or proof.get("origin") != "human":
        return False
    for field in ("source", "revision", "location", "reviewer", "text"):
        if not isinstance(proof.get(field), str) or not proof[field].strip():
            return False
    quote = confirmation.get("quote")
    if not isinstance(quote, str) or not quote.strip() or quote not in proof["text"]:
        return False
    if proof.get("target") != observation["reference"]:
        return False
    for key in ("purpose", "rule_ref"):
        if not observation[key] or confirmation.get(key) != observation[key] or proof.get(key) != observation[key]:
            return False
    label = confirmation.get("eligibility")
    return label in ("allowed", "forbidden") and label == proof.get("eligibility")


def _merge(observations, records):
    evidence = _index(records.get("evidence", []))
    confirmations = defaultdict(list)
    for _, record in sorted(_index(records.get("confirmations", [])).items()):
        confirmations[record["observation_id"]].append(record)

    # The same cell may have been selected in one query and ambiguous in another.
    # Neither outcome changes the observation's identity or its eligibility.
    context_keys = ("date", "diagnosis", "result", "selected", "selection_reason", "source_context")
    occurrences = defaultdict(list)
    facts = []
    for item in observations:
        context = {k: item[k] for k in context_keys}
        occurrences[item["id"]].append(deepcopy(context))
        facts.append({k: v for k, v in item.items() if k not in context_keys})

    groups = {}
    for oid, item in sorted(_index(facts).items()):
        ref = item["reference"]
        # Identity is only used for deduplication and attaching proof, never for meaning.
        identity = (ref["source"], ref["revision"], ref["location"])
        if not all(identity):
            identity = ("missing", oid)
        rule = item["rule_ref"] or {}
        key = (identity, item["purpose"], rule.get("id"), rule.get("revision"),
               tuple(sorted(item["scope"].items())), item["model_version"])
        if key not in groups:
            groups[key] = dict(deepcopy(item), aliases=[], occurrences=[],
                               confirmations=[], rejected_confirmations=[])
        merged = groups[key]
        merged["aliases"].append(oid)
        merged["occurrences"].extend(dict(context, id=oid) for context in occurrences[oid])
        if item["cell"] != merged["cell"]:
            merged["missing"] = sorted(set(merged["missing"] + ["consistent_observation"]))
        for confirmation in confirmations[oid]:
            proof = evidence.get(confirmation.get("evidence_id"))
            if _verified(item, confirmation, proof):
                merged["confirmations"].append(dict(deepcopy(confirmation), evidence=deepcopy(proof)))
            else:
                merged["rejected_confirmations"].append(confirmation["id"])

    for obs in groups.values():
        obs["occurrences"].sort(key=lambda row: json.dumps(row, sort_keys=True))
        for field in context_keys:
            values = [r[field] for r in obs["occurrences"]]
            obs[field] = values[0] if all(v == values[0] for v in values) else None
        labels = {c["eligibility"] for c in obs["confirmations"]}
        obs["eligibility"] = "conflict" if len(labels) > 1 else next(iter(labels), "unknown")
    return list(groups.values())


def _finding(items, kind, reason, action, *, missing=(), question=None):
    result = dict(kind=kind, reason=reason, next_action=action,
                  pair=[o["id"] for o in items] if len(items) == 2 else [],
                  observation_ids=[o["id"] for o in items],
                  evidence_ids=sorted({c["evidence_id"] for o in items for c in o["confirmations"]}),
                  references=[o["reference"] for o in items], roles=[o["role"] for o in items],
                  missing=sorted(set(missing)))
    for field in ("purpose", "rule_ref", "scope", "model_version"):
        if items and all(o[field] == items[0][field] for o in items):
            result[field] = items[0][field]
    if question:
        result["question_if_unresolved"] = question
    return result


def _describe(obs):
    ref = obs["reference"]
    return f'{ref["source"]} {ref["revision"]} {ref["location"]}'


def _compare(a, b):
    pair = (a, b)
    for key in ("purpose", "rule_ref"):
        if a[key] and b[key] and a[key] != b[key]:
            return _finding(pair, "different_scope", "different_" + key, "compare_within_scope")
    for key, value in a["scope"].items():
        if value and b["scope"].get(key) and value != b["scope"][key]:
            return _finding(pair, "different_scope", "different_" + key, "compare_within_scope")

    missing = a["missing"] + b["missing"]
    if missing:
        return _finding(pair, "insufficient_evidence", "incomplete_observation", "repair_input_or_mapping",
                        missing=missing, question="原資料、欄対応、適用規定の不足項目を確認できますか？")
    if a["model_version"] != b["model_version"]:
        return _finding(pair, "different_scope", "different_model_version", "compare_within_scope")
    if a["role"] != b["role"] or a["header"] != b["header"]:
        return _finding(pair, "existing_distinction", "different_role_or_header", "review_existing_mapping")
    if a["role"] != "measured":
        return _finding(pair, "existing_distinction", "not_measurement", "review_existing_mapping")

    labels = {a["eligibility"], b["eligibility"]}
    if "unknown" in labels:
        return _finding(pair, "insufficient_evidence", "unconfirmed_eligibility", "verify_eligibility",
                        missing=["eligibility"], question="この用途で各候補を使用できる根拠はありますか？")
    if labels == {"allowed"}:
        return _finding(pair, "no_contrast", "both_allowed", "inspect_aggregation",
                        question="複数の実測値をどのように集約する規定ですか？")
    if labels == {"forbidden"}:
        return _finding(pair, "no_contrast", "both_forbidden", "find_eligible_measurement")
    allowed, forbidden = (a, b) if a["eligibility"] == "allowed" else (b, a)
    return _finding(pair, "candidate_for_refinement", "same_representation_opposite_eligibility",
                    "inspect_source_context",
                    question=f"この規定で{_describe(allowed)}を使い、{_describe(forbidden)}を除外する条件はどこに記載されていますか？")


def analyze(observations, records):
    """Compare all distinct observations in one investigation without changing the inputs."""
    items = _merge(observations, records)
    findings, usable = [], []
    for obs in items:
        if obs["eligibility"] == "conflict":
            findings.append(_finding([obs], "evidence_conflict", "contradictory_confirmations",
                                     "reconcile_evidence", question="相反する確認記録の適用条件を確認できますか？"))
        else:
            usable.append(obs)
    findings.extend(_compare(a, b) for a, b in combinations(usable, 2))
    if not findings:
        findings.append(_finding(usable, "insufficient_evidence", "need_distinct_observations",
                                 "collect_observations", missing=["distinct_observations"]))
    return dict(observations=items, findings=findings)
