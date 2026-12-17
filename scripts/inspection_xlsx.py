"""Interpret a bounded single-sheet table as a synthetic inspection."""
import re
import unicodedata

if __package__:
    from .table_xlsx import ADDRESS, MAX_BYTES, NS, _require, read_sheet
else:
    from table_xlsx import ADDRESS, MAX_BYTES, NS, _require, read_sheet

LABELS = {"Via": "via", "識別名": "via", "ID": "via", "区分": "category",
          "検査区分": "category", "単位": "unit", "判定": "status"}
PARENTS = {"加工後実測": "measured", "実測": "measured", "設計": "design"}


def _label(value):
    return "".join(unicodedata.normalize("NFKC", str(value)).split())


def _columns(rows, root):
    headings = {i: {c: _label(v) for c, v in row.items()} for i, row in rows.items()}
    candidates = [i for i, row in headings.items()
                  if {"via", "category"} <= {LABELS.get(v) for v in row.values()}]
    _require(len(candidates) == 1, "ambiguous_header")
    start = candidates[0]
    top = headings[start]
    if any(label in PARENTS for label in top.values()):
        bottom = start + 1
        _require(bottom in headings, "missing_child_header")
        leaf = headings[bottom]
    else:
        bottom = start
        leaf = top
        top = headings.get(start - 1, {})
    for merge in root.iter(NS + "mergeCell"):
        bounds = [ADDRESS.fullmatch(a) for a in merge.get("ref", "").split(":")]
        _require(len(bounds) == 2 and all(bounds) and all(int(b[2]) <= bottom for b in bounds),
                 "merged_data")
        # Only the upper anchor of a merged header stores a value. An apparently
        # blank cell beside it cannot be treated as an independent flat heading.
        if int(bounds[1][2]) >= bottom - 1:
            _require(bounds[0][1] == bounds[1][1] and
                     top.get(bounds[0][1]) in LABELS and bounds[0][1] not in leaf,
                     "ambiguous_merged_header")
    columns = {}
    for col in (top | leaf if start < bottom else leaf):
        parent = top.get(col, "") if col in leaf else ""
        label = leaf.get(col) or top[col]
        if label in LABELS:
            if label == "単位":
                _require(not parent or PARENTS.get(parent) == "measured", "conflicting_header")
            else:
                _require(parent not in PARENTS, "conflicting_header")
            field = LABELS[label]
        else:
            if label.startswith(("CD", "径")):
                _require(not parent or parent in PARENTS, "unknown_parent")
                label = parent + label
            elif parent:
                raise ValueError("conflicting_header")
            match = re.fullmatch(r"(加工後実測|実測|設計)?(?:径|CD)(?:\(nm\)|\[nm\])?", label)
            _require(match, "unknown_header")
            role = PARENTS.get(match[1])
            nm = label.endswith(("(nm)", "[nm]"))
            if role == "measured":
                field = "measured_diameter_nm" if nm else "measured_diameter"
                _require(not any(f.startswith("measured_") for f in columns), "duplicate_header")
            elif role == "design":
                _require(nm, "missing_design_unit")
                field = "design_diameter_nm"
            else:
                field = "diameter_nm" if nm else "untyped"
        _require(field not in columns, "duplicate_header")
        columns[field] = col
    return bottom, columns

def read_inspections(data: bytes) -> list[dict]:
    """Reject the entire table on a structural failure."""
    name, root, rows = read_sheet(data)
    last_header, columns = _columns(rows, root)
    seen = set()
    results = []
    for i, values in rows.items():
        if i <= last_header:
            continue
        _require(values.keys() <= set(columns.values()), "unlabelled_data")
        fields = {key: values[c] for key, c in columns.items() if c in values and key not in ("status", "untyped")}
        via = fields.get("via")
        _require(isinstance(via, str) and via not in seen, "missing_or_duplicate_id")
        seen.add(via)
        record = {"sheet": name, "row": i, "input": fields,
                  "cells": {key: col + str(i) for key, col in columns.items() if key != "status"}}
        if columns.get("untyped") in values or "diameter_nm" in fields:
            record["hold_reason"] = "ambiguous_measurement"
        results.append(record)
    _require(1 <= len(results) <= 50, "invalid_row_count")
    return results
