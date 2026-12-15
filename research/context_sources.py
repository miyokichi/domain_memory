"""B1: resolve source links, mask paired text, and restore provenance after B2."""
from collections import defaultdict
from dataclasses import asdict, dataclass

from context_diff import KINDS, exclusion, extract


@dataclass(frozen=True)
class Citation:
    observation_id: str
    document_id: str
    revision: str
    sheet: str
    cell: str
    kind: str
    quote: str
    source_cell: str | None
    field: str


_ACTIONS = {
    "scope_mismatch": "目的・規定・適用範囲・知識版が一致する観測を確認する",
    "reference_mismatch": "観測IDと資料名・版・シート・番地を原記録で照合する",
    "revision_mismatch": "観測が参照する版の資料を取得する",
    "evidence_mismatch": "確認記録の対象と根拠IDを3Aで再確認する",
    "missing_context": "各観測に対応する行名・注記とその参照元を取得する",
    "missing_link": "原資料で注記・見出しから各観測への個別の対応を確認する",
    "shared_context": "共通注記以外に個別の根拠を探す",
    "ambiguous_link": "複数の参照のうち対応する原文を特定する",
    "one_sided_context": "両観測で同じ種類の根拠を取得する",
    "missing_quote": "対応する参照元の原文を取得する",
    "mixed_decision": "採否の記載を含まない原文を取得する",
    "decision_log": "採否記録とは別に観測時の記述を取得する",
    "style": "表示の違いを説明する凡例と対応関係を確認する",
    "reference_in_quote": "資料名・番地を分離した記述を取得する",
    "numeric_difference": "数値以外の観測条件を確認する",
    "signed_measurement": "符号付きの数値を含まない原文を取得する",
    "common_text": "共通文以外に観測別の記述を探す",
    "one_sided_text": "両側に対応する記述があるか確認する",
    "no_template": "対応する定型文または構造化された行名を探す",
}


def _hold(reason):
    return dict(status="insufficient_context", sources=[], differences=[],
                reason=reason, next_action=_ACTIONS[reason])


def _compare(citations, fallback):
    """Keep identity, coordinates, the full case and its ordering outside extract()."""
    sources, differences, templates = [], [], {}
    reasons = []
    for kind in KINDS:
        items = [c for c in citations if c.kind == kind]
        if not items:
            continue
        if len(items) == 1:
            reasons.append("one_sided_context")
            continue
        if len(items) != 2 or items[0].observation_id == items[1].observation_id:
            reasons.append("ambiguous_link")
            continue
        rejected = [exclusion(c.quote) for c in items]
        if any(rejected):
            reasons.extend(r for r in rejected if r)
            continue
        # Canonical order depends only on the text, never on eligibility or IDs.
        anonymous = dict(zip(("a", "b"), sorted(items, key=lambda c: c.quote)))
        result = extract(kind, {key: c.quote for key, c in anonymous.items()}, offset=len(differences))
        if not result["differences"]:
            reasons.append(result["reason"])
            continue
        sources.extend(asdict(c) for c in anonymous.values())
        templates[kind] = result["template"]
        for d in result["differences"]:
            spans = {anonymous[key].observation_id: span for key, span in d["spans"].items()}
            differences.append(dict(id=d["id"], kind=kind, spans=spans))
    if not differences:
        return _hold(reasons[0] if reasons else fallback)
    return dict(status="contrast", sources=sources, differences=differences, templates=templates,
                excluded_reasons=reasons)


def analyze_pair(case):
    """Independent sheet fixture. Only explicit links within an exact document can qualify."""
    result = dict(case_id=case["case_id"])
    observations = case.get("observations", [])
    keys = ("document_id", "revision", "sheet")
    if (len(observations) != 2 or any(not o.get("id") for o in observations)
            or observations[0]["id"] == observations[1]["id"]
            or len({tuple(o.get(k) for k in (*keys, "cell")) for o in observations}) != 2):
        return result | _hold("reference_mismatch")
    citations, excluded = [], set()
    for obs in observations:
        sheets = [doc for doc in case.get("documents", [])
                  if all(obs.get(k) and doc.get(k) == obs[k] for k in ("document_id", "sheet"))]
        matches = [doc for doc in sheets if obs.get("revision") and doc.get("revision") == obs["revision"]]
        if sheets and not matches:
            return result | _hold("revision_mismatch")
        target = obs.get("cell")
        if len(matches) != 1 or not target or target not in matches[0].get("cells", {}):
            return result | _hold("reference_mismatch")
        doc = matches[0]
        # Repeated edges from one cell must not disguise a shared note.
        links, roles = defaultdict(set), defaultdict(set)
        for edge in doc.get("edges", []):
            address = edge.get("source")
            if address and isinstance(edge.get("targets"), list):
                links[address].update(edge["targets"])
                roles[address].add(edge.get("kind"))
        for address, targets in links.items():
            if target not in targets:
                continue
            if len(roles[address]) != 1:
                excluded.add("ambiguous_link")
                continue
            kind, = roles[address]
            if kind not in KINDS:
                excluded.add(kind)
            elif len(targets) != 1:
                if kind == "note":
                    excluded.add("shared_context")
            elif address != target:
                citations.append(Citation(obs["id"], *(obs[k] for k in keys), target,
                                          kind, doc["cells"].get(address), address, "cells"))
    fallback = next((k for k in ("decision_log", "style", "ambiguous_link", "shared_context") if k in excluded),
                    "missing_link")
    return result | _compare(citations, fallback)


_SCOPE = ("purpose", "rule_ref", "scope", "model_version")


def _confirmed_pair(case, finding, requests, isolated):
    pair = sorted(finding["pair"])
    items = sorted((o for o in case.get("observations", []) if o.get("id") in pair), key=lambda o: o["id"])
    if (len(set(pair)) != 2 or len(pair) != 2 or isolated.intersection(pair)
            or [o["id"] for o in items] != pair):
        return _hold("reference_mismatch")
    if any(not finding.get(k) or obs.get(k) != finding[k] for obs in items for k in _SCOPE):
        return _hold("scope_mismatch")
    refs = [o.get("reference") or {} for o in items]
    if (refs[0] == refs[1] or any(ref not in (finding.get("references") or []) for ref in refs)
            or any(not isinstance(ref.get(k), str) or not ref[k].strip()
                   for ref in refs for k in ("source", "revision", "location"))):
        return _hold("reference_mismatch")

    # 3A already verified the human confirmations. Re-check their links, without
    # reading eligibility, confirmation prose, decisions, or any score.
    evidence_ids, confirmation_ids = set(), set()
    citations = []
    for obs in items:
        ref = obs["reference"]
        if not obs.get("confirmations"):
            return _hold("evidence_mismatch")
        for confirmation in obs["confirmations"]:
            proof = confirmation.get("evidence") or {}
            if (proof.get("target") != ref or proof.get("confirmed") is not True
                    or proof.get("origin") != "human" or not confirmation.get("id")
                    or not proof.get("id") or proof["id"] != confirmation.get("evidence_id")
                    or confirmation.get("observation_id") not in obs.get("aliases", [])
                    or any(r.get(k) != finding[k] for r in (confirmation, proof)
                           for k in ("purpose", "rule_ref"))):
                return _hold("evidence_mismatch")
            evidence_ids.add(proof["id"])
            confirmation_ids.add(confirmation["id"])

        originals = [cell for request in requests
                     if request.get("purpose") == obs["purpose"]
                     and request.get("model_version") == obs["model_version"]
                     and all(request["query"].get(k) == v for k, v in obs["scope"].items())
                     for cell in request["query"]["cells"] if cell.get("id") == obs["id"]]
        sheet, _, target = ref["location"].rpartition("!")
        if (not originals or not sheet or not target
                or any((obs.get("cell") or {}).get(k) != v for k, v in ref.items())
                or any(cell.get(k) != v for cell in originals for k, v in ref.items())
                or any(cell.get("source_context") != obs.get("source_context") for cell in originals)):
            return _hold("reference_mismatch")
        if obs.get("source_context") is not None:
            # The attached field is traceable, but its own sheet address was not recorded.
            citations.append(Citation(obs["id"], ref["source"], ref["revision"], sheet,
                                      target, "note", obs["source_context"], None, "source_context"))
    if evidence_ids != set(finding.get("evidence_ids", [])):
        return _hold("evidence_mismatch")
    return dict(references=refs, confirmation_ids=sorted(confirmation_ids),
                evidence_ids=sorted(evidence_ids)) | _compare(citations, "missing_context")


def analyze_confirmed(cases, originals):
    """Only confirmed 3A findings can open an investigation. Never form new pairs."""
    requests = defaultdict(list)
    for record in originals:
        requests[record["id"]].extend(record["requests"])
    rows = []
    for case in cases:
        isolated = {oid for f in case["findings"] if f["kind"] == "evidence_conflict"
                    for oid in f["observation_ids"]}
        for finding in case["findings"]:
            if finding["kind"] != "candidate_for_refinement":
                continue
            meta = {key: finding.get(key) for key in _SCOPE}
            meta.update(case_id=case["id"], pair=sorted(finding["pair"]))
            rows.append(meta | _confirmed_pair(case, finding, requests[case["id"]], isolated))
    return rows
