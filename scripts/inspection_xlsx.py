"""Read one bounded, synthetic inspection table. No formula evaluation or file access."""
from io import BytesIO
import math
import re
from struct import error as StructError
import unicodedata
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

MAX_BYTES = 2 * 1024 * 1024
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
ADDRESS = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")
LABELS = {"Via": "via", "識別名": "via", "ID": "via", "区分": "category",
          "検査区分": "category", "単位": "unit", "判定": "status"}
PARENTS = {"加工後実測": "measured", "実測": "measured", "設計": "design"}


def _require(ok, reason="invalid_xlsx"):
    if not ok:
        raise ValueError(reason)


def _xml(book, name):
    # Only UTF-8 OOXML parts. Reject entity declarations before parsing.
    xml = book.read(name).decode("utf-8-sig")
    _require("\0" not in xml and "<!" not in xml and xml.count("<") <= 100_000,
             "unsupported_xml")
    return ET.fromstring(xml)


def _worksheet(book):
    files = book.infolist()
    _require(len(files) <= 128 and sum(f.file_size for f in files) <= 4 * MAX_BYTES,
             "workbook_too_large")
    names = {f.filename.casefold() for f in files}
    _require(len(files) == len(names) and all(
        f.compress_type in (ZIP_STORED, ZIP_DEFLATED) and not f.flag_bits & 1 for f in files))
    _require(not any(n.endswith(".bin") or n.startswith("xl/externallinks/") for n in names),
             "unsupported_workbook")
    workbook = _xml(book, "xl/workbook.xml")
    _require(workbook.tag == NS + "workbook")
    sheets = workbook.findall(f"{NS}sheets/{NS}sheet")
    _require(len(sheets) == 1 and sheets[0].get("state", "visible") == "visible",
             "expected_one_visible_sheet")
    sheet = sheets[0]
    _require(sheet.attrib["name"].strip())
    rels = _xml(book, "xl/_rels/workbook.xml.rels")
    links = [r for r in rels if r.get("Id") == sheet.attrib[RID]]
    _require(len(links) == 1 and links[0].get("TargetMode", "Internal") == "Internal")
    target = links[0].attrib["Target"].removeprefix("/xl/")
    _require(re.fullmatch(r"worksheets/[\w.-]+\.xml", target))
    root = _xml(book, "xl/" + target)
    _require(root.tag == NS + "worksheet" and len(root.findall(NS + "sheetData")) == 1)
    _require(root.find(".//" + NS + "f") is None, "formula_not_supported")
    _require(root.find(".//" + NS + "conditionalFormatting") is None, "conditional_formatting")
    for el in root.iter():
        if el.tag in (NS + "col", NS + "row", NS + "sheetFormatPr"):
            _require(el.get("hidden", "0") in ("0", "false") and
                     el.get("zeroHeight", "0") in ("0", "false") and
                     float(el.get("ht", "1")) > 0 and float(el.get("width", "1")) > 0,
                     "hidden_data")
    return sheet.attrib["name"], root


def _text(item):
    _require(item is not None)
    parts = item.findall(NS + "t")
    runs = item.findall(NS + "r")
    # Japanese reading aids are metadata, not additional characters in the cell.
    allowed = {NS + key for key in ("t", "r", "rPh", "phoneticPr")}
    _require(all(n.tag in allowed for n in item) and len(parts) <= 1 and not (parts and runs)
             and not (item.text or "").strip(), "invalid_cell")
    for run in runs:
        _require(len(run.findall(NS + "t")) == 1, "invalid_cell")
        parts.append(run.find(NS + "t"))
    _require(all(not len(part) for part in parts), "invalid_cell")
    text = "".join(n.text or "" for n in parts)
    _require(len(text) <= 256, "cell_too_long")
    return text.strip()


def _number(raw):
    _require(len(raw) <= 32 and re.fullmatch(r"-?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?", raw, re.ASCII))
    value = int(raw) if re.fullmatch(r"-?\d+", raw) else float(raw)
    _require(math.isfinite(value))
    return value


def _table(book, root):
    strings = []
    if "xl/sharedStrings.xml" in book.namelist():
        strings = [_text(item) for item in _xml(book, "xl/sharedStrings.xml").findall(NS + "si")]
    # Text and numbers can both be hidden by a custom format. Check inherited styles too.
    formats = [0]
    numeric = {0, 1, 2, 3, 4}
    if "xl/styles.xml" in book.namelist():
        styles = _xml(book, "xl/styles.xml")
        custom = set()
        for fmt in styles.findall(f"{NS}numFmts/{NS}numFmt"):
            fid = int(fmt.attrib["numFmtId"])
            _require(fid >= 164 and fid not in custom, "unsupported_number_format")
            custom.add(fid)
            if re.fullmatch(r"(?:#,##)?0(?:\.0+)?", fmt.attrib["formatCode"]):
                numeric.add(fid)
        formats = [int(x.get("numFmtId", "0")) for x in styles.findall(f"{NS}cellXfs/{NS}xf")]

    def visible(style, text=False):
        index = int(style)
        _require(0 <= index < len(formats) and
                 (formats[index] in numeric or (text and formats[index] == 49)),
                 "unsupported_number_format")

    for col in root.iter(NS + "col"):
        if "style" in col.attrib:
            visible(col.get("style"))
    rows = {}
    for row in root.find(NS + "sheetData"):
        _require(row.tag == NS + "row", "invalid_row")
        if "s" in row.attrib:
            visible(row.get("s"))
        i = int(row.attrib["r"])
        _require(i not in rows and 1 <= i <= 256, "invalid_row")
        rows[i] = {}
        seen = set()
        for cell in row:
            _require(cell.tag == NS + "c", "invalid_cell")
            ref = ADDRESS.fullmatch(cell.attrib["r"])
            _require(ref and int(ref[2]) == i and ref[1] not in seen, "invalid_cell")
            col = ref[1]
            seen.add(col)
            _require(len(seen) <= 64, "too_many_columns")
            kind = cell.get("t", "n")
            _require(kind in ("n", "s", "str", "inlineStr"), "unsupported_cell_type")
            _require(not (cell.text or "").strip() and len(cell) <= 1, "invalid_cell")
            if not len(cell):
                continue
            visible(cell.get("s", "0"), text=kind != "n")
            node = cell[0]
            _require(not (node.tail or "").strip(), "invalid_cell")
            if kind != "inlineStr":
                _require(node.tag == NS + "v" and not len(node), "invalid_cell")
                raw = node.text or ""
            if kind == "inlineStr":
                value = _text(cell.find(NS + "is"))
            elif not raw:
                continue
            elif kind == "str":
                _require(len(raw) <= 256, "cell_too_long")
                value = raw.strip()
            elif kind == "s":
                index = int(raw)
                _require(0 <= index < len(strings))
                value = strings[index]
            else:
                value = _number(raw)
            if value != "":
                rows[i][col] = value
    return {i: rows[i] for i in sorted(rows) if rows[i]}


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
        bounds = [ADDRESS.fullmatch(a) for a in merge.attrib["ref"].split(":")]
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


def _extract(book):
    name, root = _worksheet(book)
    rows = _table(book, root)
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


def read_inspections(data: bytes) -> list[dict]:
    """Return evidence-linked model inputs. Any structural failure rejects the entire table."""
    _require(isinstance(data, bytes) and 0 < len(data) <= MAX_BYTES, "invalid_workbook_size")
    try:
        with ZipFile(BytesIO(data)) as book:
            return _extract(book)
    except (BadZipFile, zlib.error, StructError, ET.ParseError, EOFError, OSError, OverflowError,
            RuntimeError, LookupError) as exc:
        raise ValueError("invalid_xlsx") from exc
