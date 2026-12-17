"""Suggest bindings using local labels and the first few values. Never authorize use."""
from collections import Counter
import re
import unicodedata

from .common import Problem
from .concepts import check_header, concept_for
from .tables import _binding


def clean(label):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", label).casefold())


def _other_period(label):
    return re.search(r"旧|過去|以前|先々?(?:月|週|期|年)|昨年|前(?:月|週|期|年|日|回|版)|"
                     r"廃止|無効|取消済|参考|使用禁止|使わない|previous|former|^old", label)


def _rank(model, group, field, label, sample):
    try:
        _binding([field], {field["name"]: label}, {label: 0})
        check_header(model, group, field, label)
    except Problem:
        return 0
    concept = concept_for(model, group, field["name"]) or {}
    name = clean(label)
    if field.get("unit"):
        unit = re.escape(clean(field["unit"]))
        name = re.sub(r"(?:\(" + unit + r"\)|\[" + unit + r"\])$", "", name)
    words = [clean(s) for s in (field["name"], field["meaning"], *concept.get("aliases", []))]
    if name in words:
        return 3
    # A historical column can have exactly the same values and unit as today's input.
    # Only an explicit field label or previously cited alias can identify it positively.
    if _other_period(name):
        return 0
    if any(name.endswith(clean(s)) for s in concept.get("distinct", [])):
        return 0
    if any(name.endswith(w) for w in words if len(w) >= 2):
        return 2
    if field["type"] == "text" and field.get("choices"):
        observed = {str(s[label]) for s in sample if s.get(label) not in ("", None)}
        if len(observed) >= 2 and observed <= set(field["choices"]):
            return 1
    return 0


def suggest(info):
    """Unique matches only. Competing fields never silently share a column."""
    if info.get("binding"):
        # A human correction overrides even an exact spelling match.
        previous = info["binding"]
        return {"binding": previous, "missing": [],
                "reasons": {label: f"同じ版と書式で確認済み（{info['reuse']}）"
                            for group in ("columns", "item_columns")
                            for label in previous.get(group, {}).values()}}
    headers = info["headers"]
    model = info["model"]
    binding = {key: info[key] for key in ("version", "source", "header_row")}
    binding["columns"] = {}
    reasons, missing = {}, []
    key_candidates = [h for h in headers if not _other_period(clean(h)) and
                      re.search(r"(?:番号|id|no\.?)$", clean(h)) and
                      not re.search(r"[a-z](?:id|no\.?)$", clean(h))]
    if len(key_candidates) == 1:
        binding["key"] = key_candidates[0]
    else:
        missing.append("案件の識別欄")
    picks = []
    for group, key in (("inputs", "columns"), ("items", "item_columns")):
        for field in model.get(group, []):
            ranks = {h: _rank(model, group, field, h, info["sample"]) for h in headers}
            top = max(ranks.values(), default=0)
            choices = [h for h, rank in ranks.items() if rank == top and rank]
            picks.append((field, key, choices[0] if len(choices) == 1 else None, top))
    used = Counter(h for _, _, h, _ in picks)
    if "key" in binding:
        used[binding["key"]] += 1
    descriptions = {1: "先頭の複数の値が区分に一致", 2: "項目名または別名が末尾に一致", 3: "項目名または別名が一致"}
    for field, key, label, rank in picks:
        if not label or used[label] > 1:
            if not field.get("optional"):
                missing.append(field["meaning"])
            continue
        binding.setdefault(key, {})[field["name"]] = label
        reasons[label] = descriptions[rank]
    if not reasons and not missing:
        missing.append("入力項目")
    return {"binding": binding, "missing": missing, "reasons": reasons}
