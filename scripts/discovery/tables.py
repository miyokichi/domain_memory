"""Read a row or a group of item rows using only explicit header bindings.

The learner chooses the columns. It does not transcribe quantities, drop cases,
apply a business rule or select which rows to score.
"""
import csv
import re
import unicodedata

from .common import Problem, decode, encode, many, obj, require, text


def _rows(source, header_row):
    raw = source["text"].split("\n")
    if source["title"].lower().endswith(".xlsx") and raw[0].startswith("シート "):
        for line_no, line in enumerate(raw[1:], 2):
            if line.startswith("結合セル "):
                parts = line.split(" ", 1)[1].split(":")
                require(all(re.fullmatch("[A-Z]+[1-9][0-9]*", p) and
                            int(re.search("[0-9]+", p)[0]) < header_row for p in parts),
                        "merged_table_cells")
                continue
            row, index = {}, None
            for token in line.split("\t"):
                addr, sep, value = token.partition("=")
                m = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]*)", addr)
                require(sep and m and m[1] not in row and index in (None, int(m[2])), "invalid_table")
                index = int(m[2])
                row[m[1]] = decode(value)
            yield index, line_no, row
        return
    require(len(raw) >= header_row, "missing_header")
    separator = "\t" if "\t" in raw[header_row-1] else ","
    for n, line in enumerate(raw, 1):
        if not line.strip() or n < header_row:
            continue
        try:
            values = next(csv.reader([line], delimiter=separator, strict=True))
        except (csv.Error, StopIteration) as exc:
            raise Problem("invalid_table", str(n)) from exc
        yield n, n, dict(enumerate(values))


def _type(spec, value):
    if value is None or value == "":
        return None
    if spec["type"] == "text":
        return str(value)
    if type(value) is not str:
        return value
    if spec["type"] == "integer" and re.fullmatch(r"-?[0-9]{1,16}", value):
        return int(value)
    if spec["type"] == "number" and re.fullmatch(r"-?[0-9]{1,16}(\.[0-9]{1,15})?", value):
        return float(value) if "." in value else int(value)
    if spec["type"] == "boolean" and value in ("true", "false"):
        return value == "true"
    return value  # The normal type / range gate holds malformed input.


def _binding(specs, mapping, headings):
    require(isinstance(mapping, dict), "invalid_column_mapping")
    fields = {spec["name"]: spec for spec in specs}
    require(mapping.keys() <= fields.keys(), "unknown_model_column")
    for name, header in mapping.items():
        require(text(header, name) in headings, "unknown_header", header)
        # Explicit unit suffixes must agree. A missing suffix still requires
        # the learner or operator to check the column meaning in its source.
        expected = fields[name].get("unit")
        if expected:
            suffix = re.search(r"(?:\(([^()]+)\)|\[([^\[\]]+)\])\s*$",
                               unicodedata.normalize("NFKC", header))
            if suffix:
                declared = (suffix[1] or suffix[2]).strip()
                require(declared == unicodedata.normalize("NFKC", expected).strip(),
                        "confirm_header_unit", f"{header} / {expected}")
    require(len(set(mapping.values())) == len(mapping), "ambiguous_column")
    return {name: (fields[name], headings[header]) for name, header in mapping.items()}


def _record(binding, values):
    return {name: _type(spec, values.get(col)) for name, (spec, col) in binding.items()}


def extract(model, source, arg):
    obj(arg, ("version", "source", "columns"), ("header_row", "key", "item_columns"))
    start = arg.get("header_row", 1)
    require(type(start) is int and 1 <= start <= 256, "invalid_header_row")
    dataset = list(_rows(source, start))
    header = next((row for n, _, row in dataset if n == start), None)
    require(header and all(type(v) is str and v.strip() for v in header.values()), "missing_header")
    headings = {v: k for k, v in header.items()}
    require(1 <= len(headings) == len(header) <= 64, "duplicate_or_invalid_header")
    job = _binding(model["inputs"], arg["columns"], headings)
    details = _binding(model.get("items", []), arg.get("item_columns", {}), headings)
    require(job or details, "empty_mapping")
    if model.get("items"):
        require(details, "item_columns_required")
    key = arg.get("key")
    if "key" in arg:
        require(text(key, "key") in headings, "unknown_header", key)
    rows = [(n, line, row) for n, line, row in dataset if n > start]
    many(rows, "data rows", 1, 200)
    records = {}
    for n, line, values in rows:
        require(values.keys() <= header.keys(), "unlabelled_data", str(n))
        if type(next(iter(values))) is int:
            require(len(values) == len(header), "ragged_table", str(n))
        if key is None:
            label = "all" if details else str(n)
        else:
            value = values.get(headings[key])
            require(value is not None, "empty_table_key", str(n))
            label = text(str(value), "key value", 160)
        case = _record(job, values)
        entry = records.setdefault(label, {"key": label, "rows": [], "lines": [], "inputs": case})
        require(details or not entry["rows"], "duplicate_table_key", label)
        require(all(entry["inputs"][k] == v for k, v in case.items()), "inconsistent_group", label)
        if details:
            entry["inputs"].setdefault("items", []).append(_record(details, values))
        entry["rows"].append(n)
        entry["lines"].append(line)
    require(len(records) <= 100, "too_many_cases")
    cases = list(records.values())
    require(len(encode(cases)) <= 180000, "table_too_large")
    return list(headings), cases
