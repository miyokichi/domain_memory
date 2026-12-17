"""Local candidate inputs for an operator to check. Never choose a correct answer."""
from datetime import date, timedelta
from itertools import islice, zip_longest
import re
import unicodedata

from .common import encode
from .engine import input_problem
from .independent import finite_cases, signature


def _literals(model):
    # Only propose nearby values. A number in a quotation is not a rule or even
    # necessarily a quantity in the same unit as the field.
    integers, days = {}, {}
    token = re.compile(r"(?<![\d.])(?:\d{4}-\d{2}-\d{2}|-?[0-9]{1,15})(?![\d.])")
    seen = set()
    for rule in model["rules"]:
        for ref in rule["citations"]:
            if ref["quote"] in seen:
                continue
            seen.add(ref["quote"])
            for hit in token.finditer(unicodedata.normalize("NFKC", ref["quote"])):
                s = hit[0]
                if s.count("-") == 2:
                    try:
                        days[date.fromisoformat(s)] = None
                    except ValueError:
                        continue
                else:
                    integers[int(s)] = None
                if len(days) + len(integers) >= 24:
                    return list(integers), list(days)
    return list(integers), list(days)


def _values(spec, value, integers, days):
    if "choices" in spec or spec["type"] == "boolean":
        for v in spec.get("choices", (False, True)):
            yield v, "区分の組み合わせ"
    elif spec["type"] in ("number", "integer"):
        for key in ("min", "max"):
            if key in spec:
                yield spec[key], "入力範囲の端"
        for distance in (0, -1, 1):
            for v in integers:
                yield v + distance, "引用にある数値とその前後"
        yield 0, "ゼロを含む入力"
        if type(value) in (int, float):
            for distance in (-1, 1):
                yield value + distance, "既存例に近い値"
    elif spec["type"] == "date":
        anchors = days + ([date.fromisoformat(value)] if value and value.strip() else [])
        for distance in (0, -1, 1):
            for day in anchors:
                try:
                    yield (day + timedelta(days=distance)).isoformat(), "記載日とその前後"
                except OverflowError:
                    continue
    if spec.get("optional"):
        yield None, "任意の項目を空にした場合"


def _variations(model, seeds):
    for case in finite_cases(model):
        yield case, "検査にない入力の組み合わせ"
    integers, days = _literals(model)
    for seed in seeds:
        rows = seed.get("items")
        if rows:
            if len(rows) > 1:
                yield dict(seed, items=rows[:1]), "明細が1行の場合"
                yield dict(seed, items=rows[-1:]), "最後の明細だけの場合"
            if len(rows) < 200:
                yield dict(seed, items=rows + rows[:1]), "同じ明細がもう1行ある場合"
                for other in seeds:
                    if other.get("items"):
                        yield dict(seed, items=rows + other["items"][-1:]), "別の例の明細を加えた場合"
    for seed in seeds:
        streams = []
        for group, fields in (("inputs", model["inputs"]), ("items", model.get("items", []))):
            if group == "items" and not seed.get("items"):
                continue
            row = seed if group == "inputs" else seed["items"][0]
            for spec in fields:
                streams.append(_field_cases(seed, row, group, spec, integers, days))
        # Give each field a turn before moving to the next boundary.
        for group in zip_longest(*streams):
            yield from (item for item in group if item is not None)


def _field_cases(seed, row, group, spec, integers, days):
    name = spec["name"]
    for value, reason in _values(spec, row.get(name), integers, days):
        updated = dict(row, **{name: value})
        if group == "items":
            updated = dict(seed, items=[updated, *seed["items"][1:]])
        yield updated, f"{spec['meaning']}　{reason}"


def examples(model, tests, checked, limit=8):
    """Filter out public and previously checked examples, including equivalent row permutations."""
    seeds = [t["input"] for t in tests]
    seen = {signature(c) for c in seeds}
    seen.update(signature(c["input"]) for c in checked)
    proposals = []
    for inputs, why in islice(_variations(model, seeds[:5]), 256):
        if input_problem(model, inputs) or len(encode(inputs)) > 64000:
            continue
        key = signature(inputs)
        if key not in seen:
            proposals.append({"input": inputs, "reason": why})
            seen.add(key)
            if len(proposals) >= limit:
                break
    return proposals


def diverse_rows(proposals):
    """Offer a mixed group before repeating a single line with exactly the same values."""
    def varied(example):
        rows = example["input"].get("items", [])
        return len({encode(row) for row in rows}) > 1

    return sorted(proposals, key=varied, reverse=True)


def suggest(model, tests, checked):
    limit = 32 if finite_cases(model) else 8
    return diverse_rows(examples(model, tests, checked, limit))
