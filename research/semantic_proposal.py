"""B3 discovery and citation contracts. No knowledge publication or model I/O."""
from copy import deepcopy
import json
import re

from context_diff import exclusion


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def decode(data):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate JSON key")
        return result

    if isinstance(data, str):
        data = json.loads(data, object_pairs_hook=unique)
    require(isinstance(data, dict), "expected JSON object")
    return data


def check_span(text, span):
    require(isinstance(span, list) and len(span) == 3, "missing span")
    a, b, word = span
    require(type(a) is int and type(b) is int and 0 <= a < b <= len(text)
            and nonempty(word) and text[a:b] == word, "invalid citation")
    return a, b


FIELDS = set("temporary_id kind subject proposed_name definition exclude extract_when "
             "existing_relation missing_value_policy".split())


def check_definition(d, extra):
    require(isinstance(d, dict) and set(d) == FIELDS | extra, "definition fields")
    require(all(nonempty(d[k]) for k in FIELDS - {"exclude"}), "empty definition")
    require(isinstance(d["exclude"], list) and d["exclude"] and all(map(nonempty, d["exclude"])),
            "missing exclusions")
    require(d["missing_value_policy"] == "unknown", "missing value policy")


def _legend_matches(source, symbol, legend):
    if not all(source.get(k) and source[k] == legend.get(k)
               for k in ("document_id", "revision", "sheet", "cell", "observation_id")):
        return False
    meaning, text = legend.get("meaning"), legend.get("quote")
    return (legend.get("note") == source.get("source_cell") and nonempty(legend.get("source_cell"))
            and legend.get("link") == "explicit_legend" and nonempty(legend.get("link_evidence"))
            and legend.get("symbol") == symbol and nonempty(meaning) and meaning != symbol
            and not exclusion(text) and not exclusion(meaning)
            and any(symbol in part and meaning in part for part in re.split("[、。;；\n]", text)))


def inspect_context(case, legends=()):
    """Conservative path for confirmed investigations, separate from the sheet lab."""
    row = {k: deepcopy(case[k]) for k in ("case_id", "pair", "references", "sources", "differences",
                                         "model_version", "scope", "rule_ref", "purpose")}
    row.update(status="insufficient_context", missing=[],
               evidence_fields=["observation_id", "document_id", "revision", "sheet", "cell",
                                "source_cell", "quote", "link", "link_evidence", "legend_reference"])
    if case["status"] != "contrast":
        row["missing"].append(case["reason"])
        row["next_action"] = case["next_action"]
        return row

    sources = row["sources"]
    targets = dict(zip(row["pair"], row["references"]))
    for s in sources:
        ref = dict(source=s["document_id"], revision=s["revision"], location=f'{s["sheet"]}!{s["cell"]}')
        if targets.get(s["observation_id"]) != ref:
            row["missing"].append("reference_mismatch")
            break
    if not all(nonempty(s.get("source_cell")) and s["source_cell"] != s["cell"] for s in sources):
        row["missing"].append("source_cell")
    matched = []
    for d in row["differences"]:
        for s in sources:
            span = d["spans"].get(s["observation_id"])
            if not span or exclusion(s["quote"]):
                continue
            check_span(s["quote"], span)
            valid = [l for l in legends if _legend_matches(s, span[2], l)]
            if len(valid) == 1:
                matched.append(deepcopy(valid[0]))
    if (len(sources) != 2 or not matched or len(matched) != len(row["differences"]) * 2
            or {s["observation_id"] for s in sources} != set(row["pair"])):
        row["missing"].append("legend")
    if row["missing"]:
        row["next_action"] = "同版での注記位置、凡例と観測の対応、対応を示す根拠を確認する"
    else:
        row.update(status="scoped_candidate", legends=matched)
    return row


def mask_pair(case, batch):
    """One structural pair per discovery call. Keep the reverse mapping private."""
    require(case["status"] == "contrast" and len(case["sources"]) == 2 and nonempty(batch),
            "need a single traceable pair")
    sources = sorted(case["sources"], key=lambda s: s["quote"], reverse=True)
    require(len({s["observation_id"] for s in sources}) == 2, "duplicate observation")
    items, mapping = [], {}
    for obs, ref, source in zip("pq", "fg", sources):
        text = source["quote"]
        require(source.get("field") == "cells" and not exclusion(text)
                and all(nonempty(source.get(k)) for k in ("document_id", "revision", "sheet",
                                                          "cell", "source_cell", "observation_id"))
                and source["cell"] != source["source_cell"], "untraceable or unsafe source")
        differences = {}
        for d in case["differences"]:
            key = d["id"]
            require(nonempty(key) and key not in differences and source["kind"] == d["kind"],
                    "ambiguous difference")
            span = d["spans"].get(source["observation_id"])
            check_span(text, span)
            differences[key] = deepcopy(span)
        require(differences, "missing differences")
        items.append(dict(obs=obs, ref=ref, text=text, differences=differences))
        mapping[ref] = {k: source[k] for k in ("observation_id", "document_id", "revision",
                                              "sheet", "cell", "source_cell", "kind", "quote")}
    return dict(batch=batch, items=items), mapping


def validate_proposal(pair, response):
    response = decode(response)
    require(response.get("batch") == pair["batch"], "different batch")
    proposals = response.get("proposals")
    require(isinstance(proposals, list) and len(proposals) <= 3, "proposal count")
    if not proposals:
        require(set(response) == {"batch", "proposals", "reason"} and nonempty(response.get("reason")),
                "missing reason or unexpected fields")
        return []
    require(set(response) == {"batch", "proposals"}, "unexpected proposal metadata")
    items = {i["obs"]: i for i in pair["items"]}
    require(len(items) == len(pair["items"]) == 2, "pair required")
    checked = []
    for i, candidate in enumerate(proposals, 1):
        require(candidate not in proposals[:i-1], "duplicate proposal")
        check_definition(candidate, {"values", "status"})
        d = deepcopy(candidate)
        key, values = d["temporary_id"], d["values"]
        require(d["status"] == "proposed" and isinstance(values, list) and len(values) == 2,
                "incomplete proposal")
        seen = set()
        for v in values:
            require(isinstance(v, dict) and set(v) == {"obs", "ref", "span", "value"}, "value fields")
            obs = v["obs"]
            require(obs in items and obs not in seen, "wrong observation")
            seen.add(obs)
            item = items[obs]
            require(v["ref"] == item["ref"] and key in item["differences"], "wrong anchor")
            a, b = check_span(item["text"], v["span"])
            require(v["value"] == v["span"][2], "value mismatch")
            for slot, span in item["differences"].items():
                start, end = check_span(item["text"], span)
                if slot == key:
                    require(a <= start and end <= b, "missing original difference")
                    v["difference"] = deepcopy(span)
                else:
                    require(b <= start or end <= a, "other difference included")
        d["candidate_id"] = f'{pair["batch"]}:{i}'
        if d["kind"] == "aggregation_method":
            d["unverified"] = ["population", "aggregation_scope"]
        checked.append(d)
    return checked


def propose(masked_pair, provider):
    return validate_proposal(masked_pair, provider(deepcopy(masked_pair)))
