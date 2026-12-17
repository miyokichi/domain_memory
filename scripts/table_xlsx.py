"""Bounded single-sheet OOXML table reader. No formulas, macros or external reads."""
from io import BytesIO
import math
import re
from struct import error as StructError
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

MAX_BYTES = 2 * 1024 * 1024
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
ADDRESS = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")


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


def read_sheet(data: bytes):
    """Return the sheet name, XML for merge metadata and raw cell values per row."""
    _require(isinstance(data, bytes) and 0 < len(data) <= MAX_BYTES, "invalid_workbook_size")
    try:
        with ZipFile(BytesIO(data)) as book:
            name, root = _worksheet(book)
            return name, root, _table(book, root)
    except (BadZipFile, zlib.error, StructError, ET.ParseError, EOFError, OSError, OverflowError,
            RuntimeError, LookupError) as exc:
        raise ValueError("invalid_xlsx") from exc
