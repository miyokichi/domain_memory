"""B4 boundary for B3 citations, scope reviews and independent eligibility proofs."""
from collections import defaultdict

from eligibility import FEATURE_ACTIONS, compare
from semantic_proposal import nonempty, require
from semantic_transfer import digest, validate_transfer


def _scope_issues(frozen, predictions, domain, definitions):
    issues = []
    for source, field in ((predictions, "version"), (domain, "definition_version")):
        if source is None:
            continue
        if source.get(field) != frozen.version:
            issues.append("definition_version")
        if source.get("definition_sha256") != frozen.sha256:
            issues.append("definition_hash")
    scope = (domain or {}).get("scope", {})
    axes = (domain or {}).get("axes", list(definitions))
    if not all(nonempty(scope.get(k)) for k in ("product", "process", "line", "item", "purpose",
                                                "rule", "revision", "family", "form_revision")):
        issues.append("missing_scope")
    if any(definitions.get(k, {}).get("kind") == "aggregation_method" for k in axes):
        for field in ("aggregation_population", "aggregation_window"):
            if not nonempty(scope.get(field)):
                issues.append("missing_" + field)
    for key in axes:
        context = (domain or {}).get("axis_context", {}).get(key, {})
        if key not in definitions:
            issues.append("unknown_axis")
        elif not context:
            issues.append("axis_context_unverified")
        elif (context.get("subject") != definitions[key]["subject"]
              or not all(nonempty(context.get(k)) for k in ("unit", "coordinate"))):
            issues.append("target_mismatch")
    return issues


def _restore(frozen, rows, item, links, domain_key):
    matches = [l for l in links if l["obs"] == item["obs"] or l["ref"] == item["ref"]]
    require(len(matches) == 1, "source_mismatch")
    link = matches[0]
    require(link.get("link") == "explicit_note" and link["measurement"] != link["source_cell"]
            and all(nonempty(link.get(k)) for k in ("document", "sheet", "revision", "measurement",
                                                     "source_cell", "obs", "ref"))
            and all(link[k] == item[k] for k in link.keys() & item.keys()), "source_mismatch")
    response = []
    for r in rows:
        if r["status"] != "unknown":
            require(r.get("source") == dict(link, quote=item["text"]), "source_mismatch")
        response.append({k: v for k, v in r.items() if k != "source"})
    checked = validate_transfer(frozen, item, dict(version=frozen.version, rows=response))
    features = {r["attribute"]: {k: r[k] for k in ("value", "span", "status")} for r in checked}
    ref = {k: link[k] for k in ("document", "revision", "sheet", "measurement", "link", "ref")}
    ref["note"] = link["source_cell"]
    return dict(id=item["obs"], domain_sha256=domain_key, text=item["text"],
                reference=ref, features=features)


def _review(kind, record, proof, observation):
    if not proof or proof.get("kind") != kind or proof.get("confirmed") is not True:
        return "missing_independent_proof"
    if (proof.get("origin") != "human" or proof.get("confirmation_id") != record["id"]
            or not all(nonempty(proof.get(k)) for k in ("source", "revision", "location", "text", "reviewer"))
            or proof["reviewer"] != record.get("reviewer") or not nonempty(record.get("quote"))
            or record["quote"] not in proof["text"]):
        return "unverified_citation"
    if not observation or proof.get("obs") != observation["id"]:
        return "wrong_target"
    if any(record[k] != proof.get(k) for k in ("domain_sha256", "observation_sha256") if k in record):
        return "stale_review"
    if not observation["domain_sha256"] or proof.get("domain_sha256") != observation["domain_sha256"]:
        return "domain_mismatch"
    if proof.get("observation_sha256") != digest(observation):
        return "observation_mismatch"
    if kind == "meaning":
        if "eligibility" in record or "eligibility" in proof:
            return "mixed_evidence"
        if record.get("meaning_confirmed") is not True or proof.get("meaning_confirmed") is not True:
            return "meaning_disputed"
    elif (record.get("eligibility") != proof.get("eligibility")
          or any(record.get(k) != proof.get(k) for k in ("case_id", "candidate_set"))):
        return "eligibility_mismatch"
    return None


def _location(proof):
    return tuple(proof.get(k) for k in ("source", "revision", "location"))


def _audit(records, observations):
    proofs, claims = defaultdict(dict), defaultdict(dict)
    reserved, rejected = set(), {}
    for o in observations.values():
        ref = o["reference"]
        for cell in ("note", "measurement"):
            reserved.add((ref["document"], ref["revision"], f'{ref["sheet"]}!{ref[cell]}'))
    for proof in records.get("proofs", []):
        if not nonempty(proof.get("id")):
            rejected[digest(proof)] = "missing_proof_id"
            continue
        proofs[proof["id"]][digest(proof)] = proof
        if proof.get("kind") == "meaning":
            reserved.add(_location(proof))
    for kind in ("meaning", "eligibility"):
        for r in records.get(kind, []):
            if not nonempty(r.get("id")):
                rejected[digest(r)] = "missing_review_id"
                continue
            claims[r["id"]][kind, digest(r)] = (kind, r)
    meaning, disputed, answers = defaultdict(list), set(), []
    for key, variants in sorted(claims.items()):
        if len(variants) != 1:
            rejected[key] = "conflicting_record_id"
            continue
        (kind, record), = variants.values()
        oid = record.get("obs")
        observation = observations.get(oid)
        matches = list(proofs.get(record.get("evidence"), {}).values())
        proof = matches[0] if len(matches) == 1 else None
        reason = _review(kind, record, proof, observation)
        if reason:
            rejected[key] = reason
            if reason == "meaning_disputed":
                disputed.add(oid)
        elif kind == "meaning":
            meaning[oid].append(key)
        elif _location(proof) in reserved:
            rejected[key] = "dependent_evidence"
        else:
            answers.append(dict(record, domain_sha256=proof["domain_sha256"],
                                observation_sha256=proof["observation_sha256"]))
    return meaning, disputed, answers, rejected


def join_b3(frozen, predictions, items, links, domain=None, records=None, probes=()):
    """Only attach a proposed scope if separate meaning reviews bind that exact scope."""
    payload = frozen.payload()
    definitions = {d["temporary_id"]: d for d in payload["definitions"]}
    axes = (domain or {}).get("axes", list(definitions))
    issues = _scope_issues(frozen, predictions, domain, definitions)
    raw, grouped = defaultdict(list), defaultdict(list)
    for item in items:
        raw[item["obs"]].append(item)
    for row in predictions["rows"]:
        grouped[row["obs"]].append(row)
    errors = {e["obs"] for e in predictions.get("errors", [])}
    observations, excluded, known = {}, {}, []
    for oid in sorted(set(grouped) | errors):
        reasons = set(issues)
        if oid in errors:
            reasons.add("processing_error")
        elif len(raw[oid]) != 1:
            reasons.add("source_mismatch")
        else:
            try:
                o = _restore(frozen, grouped[oid], raw[oid][0], links, digest(domain) if domain else None)
                observations[oid] = o
                statuses = {o["features"][k]["status"] for k in axes if k in definitions}
                reasons.update(statuses - {"known"})
                if statuses == {"known"} and not reasons.intersection(
                        {"definition_version", "definition_hash", "unknown_axis"}):
                    known.append(oid)
                    state = [o["features"][k]["value"] for k in axes]
                    if domain and state not in domain["states"]:
                        reasons.add("outside_domain")
            except (KeyError, TypeError, ValueError) as error:
                reasons.add("source_mismatch" if str(error) == "source_mismatch" else "invalid_feature")
        excluded[oid] = reasons

    meaning, disputed, answers, rejected = _audit(records or {}, observations)
    for oid, reasons in excluded.items():
        if oid in disputed:
            reasons.add("meaning_disputed")
        elif oid not in meaning:
            reasons.add("meaning_unverified")
    accepted = [oid for oid, reasons in excluded.items() if not reasons]
    comparison = None
    if accepted:
        comparison = compare(payload, domain, [observations[k] for k in accepted], answers, probes)
    actions = {**FEATURE_ACTIONS, "processing_error": "retry_extraction"}
    followup = {oid: sorted({actions.get(reason, "verify_scope_and_evidence") for reason in reasons})
                for oid, reasons in excluded.items() if reasons}
    return dict(known=known, accepted=accepted, excluded={k: sorted(v) for k, v in excluded.items() if v},
                followup=followup,
                meaning_reviews=dict(meaning), eligibility_reviews=[a["id"] for a in answers],
                quarantined=rejected, comparison=comparison, observations=observations,
                definition_version=frozen.version, definition_sha256=frozen.sha256)
