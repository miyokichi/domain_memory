"""Pure B4 comparison for one scope, using reviewed observations and attestations."""
from collections import defaultdict
from itertools import product

from eligibility_plan import plan, validate_probes
from semantic_proposal import check_span, nonempty, require
from semantic_transfer import digest, freeze


FEATURE_ACTIONS = {"novel": "review_vocabulary", "unknown": "obtain_context",
                   "error": "retry_extraction", "outside_domain": "review_feasible_states"}


def _domain(definitions, domain):
    frozen = freeze(definitions)
    require(domain["definition_version"] == frozen.version
            and domain["definition_sha256"] == frozen.sha256, "definition mismatch")
    axes = domain["axes"]
    vocab = {d["temporary_id"]: d["vocabulary"] for d in definitions["definitions"]}
    require(len(set(axes)) == len(axes) and all(len(vocab.get(k, [])) == 2 for k in axes),
            "expected distinct binary axes")
    scope = domain["scope"]
    require(all(nonempty(scope.get(k)) for k in ("rule", "revision", "purpose")), "missing rule scope")
    if any(d["kind"] == "aggregation_method" and d["temporary_id"] in axes
           for d in definitions["definitions"]):
        require(all(nonempty(scope.get(k)) for k in ("aggregation_population", "aggregation_window")),
                "missing aggregation scope")
    states = domain["states"]
    require(states and all(len(s) == len(axes) and all(v in vocab[k] for k, v in zip(axes, s))
                           for s in states), "invalid reviewed state")
    require(len(set(map(tuple, states))) == len(states), "duplicate state")
    return vocab


def _positions(domain, vocab, observations):
    key = digest(domain)
    positions, excluded = {}, {}
    for oid, o in sorted(observations.items()):
        ref = o.get("reference") or {}
        issues = {}
        if o.get("domain_sha256") != key:
            issues["scope"] = "domain_mismatch"
        if (ref.get("link") != "explicit_note" or ref.get("measurement") == ref.get("note")
                or not all(nonempty(ref.get(k)) for k in ("document", "revision", "sheet", "measurement", "note"))):
            issues["reference"] = "invalid_reference"
        state = []
        for axis in domain["axes"]:
            f = (o.get("features") or {}).get(axis) or {}
            status = f.get("status", "unknown")
            if status != "known":
                issues[axis] = status if status in ("novel", "unknown", "error") else "invalid_status"
                continue
            try:
                require(nonempty(o.get("text")), "missing quote")
                check_span(o["text"], f.get("span"))
                require(f["span"][2] == f.get("value") and f["value"] in vocab[axis], "invalid value")
            except ValueError:
                issues[axis] = "invalid_citation"
                continue
            state.append(f["value"])
        if not issues and state not in domain["states"]:
            issues["state"] = "outside_domain"
        if issues:
            excluded[oid] = issues
        else:
            positions[oid] = domain["states"].index(state)
    return positions, excluded


def _confirmation_error(c, domain_key, observations, positions):
    oid = c.get("obs")
    if oid not in observations:
        return "missing_observation"
    if c.get("domain_sha256") != domain_key:
        return "domain_mismatch"
    if c.get("observation_sha256") != digest(observations[oid]):
        return "observation_mismatch"
    if not all(nonempty(c.get(k)) for k in ("reviewer", "evidence", "quote")):
        return "missing_evidence"
    if oid not in positions:
        return "excluded_observation"
    if "candidate_set" in c:
        group = c["candidate_set"]
        if not isinstance(group, list) or not all(map(nonempty, group)) or oid not in group:
            return "invalid_candidate_set"
    if c.get("eligibility") not in ("allowed", "forbidden", "unknown", "conditional"):
        return "invalid_answer"
    return None


def _constraints(labels, domain_key, observations, positions, out):
    records = defaultdict(dict)
    bindings = defaultdict(set)
    for c in labels:
        if not nonempty(c.get("id")):
            out["ignored"][digest(c)] = "missing_confirmation_id"
            continue
        records[c["id"]][digest(c)] = c
        if not _confirmation_error(c, domain_key, observations, positions):
            bindings[c["evidence"]].add(digest({k: v for k, v in c.items() if k != "id"}))
    certified, pending, groups = [], defaultdict(set), defaultdict(set)
    for key, variants in sorted(records.items()):
        if len(variants) != 1:
            out["ignored"][key] = "conflicting_record_id"
            continue
        c, = variants.values()
        issue = _confirmation_error(c, domain_key, observations, positions)
        if issue:
            out["ignored"][key] = issue
            continue
        if len(bindings[c["evidence"]]) > 1:
            out["ignored"][key] = "conflicting_evidence_id"
            continue
        oid, answer = c["obs"], c["eligibility"]
        if answer in ("unknown", "conditional"):
            pending[oid].add(c["reviewer"])
            out["ignored"][key] = answer
            continue
        if answer == "allowed" and nonempty(c.get("case_id")):
            groups[c["case_id"]].add(oid)
        certified.append(c)
    out["selection_policy_missing"] = {k: sorted(v) for k, v in groups.items() if len(v) > 1}
    answered = {c["obs"] for c in certified}
    out["counts"]["answered_observations"] = len(answered)
    out["counts"]["evidence_records"] = len({c["evidence"] for c in certified})
    out["unanswered"] = sorted(set(positions) - answered)
    out["confirmed"] = certified
    return certified, pending


def _conflict(records, positions):
    by_obs, by_state = defaultdict(list), defaultdict(list)
    for c in records:
        by_obs[c["obs"]].append(c)
        by_state[positions[c["obs"]]].append(c)

    def opposed(group):
        return len({c["eligibility"] for c in group}) > 1

    direct, conditional = [], []
    for oid, group in sorted(by_obs.items()):
        if not opposed(group):
            continue
        sets = defaultdict(list)
        for c in group:
            sets[tuple(sorted(set(c.get("candidate_set", []))))].append(c)
        if () not in sets and not any(opposed(s) for s in sets.values()):
            conditional.append(oid)
        else:
            direct.append(oid)
    if direct:
        return "evidence_conflict", direct
    if conditional:
        return "possible_set_dependency", conditional
    reverse = sorted(index for index, group in by_state.items() if opposed(group))
    if reverse:
        return "missing_dimension_or_conflict", reverse
    return None, []


def compare(definitions, domain, observations, labels, probes):
    """Compare pre-verified inputs. A single completion is never an approval."""
    validate_probes(probes)
    domain_key = digest(domain)
    out = dict(domain_sha256=domain_key, axes=domain["axes"], states=domain["states"],
               tables=[], hypothesis_ids={}, rejected={}, ignored={}, first=None, ranked=[],
               full_plan=None, counts=dict(sent=0, external_lookups=0, answered_observations=0))
    if not 1 <= len(domain["axes"]) <= 3:
        return dict(out, action="search_limit", max_axes=3, max_tables=256,
                    investigation=["対象軸は1〜3個に限定。探索範囲を再検討する"])
    vocab = _domain(definitions, domain)
    index = {}
    for o in observations:
        key = o["id"]
        require(nonempty(key) and (key not in index or index[key] == o), "ambiguous observation")
        index[key] = o
    positions, excluded = _positions(domain, vocab, index)
    out.update(positions=positions, excluded=excluded)
    out["feature_actions"] = {
        oid: {k: FEATURE_ACTIONS.get(v, "verify_source") for k, v in issues.items()}
        for oid, issues in excluded.items()}
    confirmed, pending = _constraints(labels, domain_key, index, positions, out)
    if len({c["eligibility"] for c in confirmed}) < 2:
        return dict(out, action="no_confirmed_contrast",
                    investigation=["同一範囲で使用可と使用禁止の独立した根拠を取得する"])
    issue, conflicts = _conflict(confirmed, positions)
    constraints = [(positions[c["obs"]], "1" if c["eligibility"] == "allowed" else "0", c["id"])
                   for c in confirmed]
    for bits in product("01", repeat=len(domain["states"])):
        table = "".join(bits)
        rejected_by = [key for i, bit, key in constraints if bits[i] != bit]
        if rejected_by:
            out["rejected"][table] = rejected_by
        else:
            out["tables"].append(table)
            out["hypothesis_ids"][table] = digest([domain_key, table])
    if issue:
        followup = {
            "evidence_conflict": "同一観測の相反する確認を隔離し、確認者・引用・対象を再照合する",
            "possible_set_dependency": "同一観測で併存候補だけを変えた確認を探し、集合への依存を調べる",
            "missing_dimension_or_conflict": "反例を含め適用範囲・集計条件・不足属性・誤記を再確認する",
        }
        return dict(out, action=issue, conflicts=conflicts, investigation=[followup[issue]])
    out.update(plan(domain, positions, out["tables"], probes, pending))
    out["action"] = ("candidate_only" if len(out["tables"]) == 1 else
                     "inspect_disagreement" if out["first"] else "seek_new_source")
    return out
