"""D1. Read only the fixed synthetic workbook. Resolve addresses from OOXML."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from semantic_proposal import nonempty, require
from semantic_transfer import canonical

ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "v03d_start/inputs/CD_Records.xlsx"
SYNTHETIC = "ed9808101319265ba82086921da3524c4f3fc5c8c4c018baadf6305f106a4c26"
KEYS = dict(lot="ロット", revision="資料版", mark="注記記号")
MEASURE = dict(KEYS, id="観測ID", value="実測CD (nm)", design="設計値 (nm)", run="測定回")
NOTES = dict(KEYS, quote="測定時の記録")
FOLLOW = dict(missing_key="測定行の照合キーを原記録で確認", not_found="同ロットの注記台帳を取得",
              revision_mismatch="該当する資料版の注記を取得", conflict="台帳の重複と訂正履歴を確認")


def workbook():
    require(BOOK.resolve() == BOOK, "unexpected source path")
    data = BOOK.read_bytes()
    require(sha256(data).hexdigest() == SYNTHETIC, "synthetic workbook changed")
    return data


def _xml(book, path):
    data = book.read(path)
    require(b"<!DOCTYPE" not in data, "unsupported XML")
    return ET.fromstring(data)


def _text(cell, strings):
    if cell.get("t") == "inlineStr":
        return "".join(t.text or "" for t in cell.iterfind(".//{*}t"))
    value = cell.findtext("{*}v", "")
    if cell.get("t") == "s":
        require(value.isdigit() and int(value) < len(strings), "invalid shared string")
        return strings[int(value)]
    return value


def read_sheets(data, excel=None, only=None):
    """Use little_agent cell decoders on the agent route. Do not resolve external resources."""
    sheets = {}
    with ZipFile(BytesIO(data)) as z:
        names = z.namelist()
        require(len(names) == len(set(names)) and sum(i.file_size for i in z.infolist()) < 8_000_000
                and not any("externalLinks/" in n or n.endswith(".bin") for n in names),
                "unsupported package")
        rels = _xml(z, "xl/_rels/workbook.xml.rels")
        require(all(r.get("TargetMode") != "External" for r in rels), "external relationship")
        paths = {r.get("Id"): r.get("Target") for r in rels}
        strings = []
        if "xl/sharedStrings.xml" in names:
            shared = _xml(z, "xl/sharedStrings.xml")
            strings = (excel.read_shared_strings(z) if excel else
                       ["".join(t.text or "" for t in s.iterfind(".//{*}t")) for s in shared])
        for sheet in _xml(z, "xl/workbook.xml").iterfind(".//{*}sheet"):
            name = sheet.attrib["name"]
            if only and name != only:
                continue
            rid = next(v for k, v in sheet.attrib.items() if k.endswith("}id"))
            path = paths[rid]
            path = path[1:] if path.startswith("/") else "xl/" + path
            require(name not in sheets and re.fullmatch(r"xl/worksheets/[^/]+\.xml", path),
                    "invalid worksheet reference")
            cells = sheets[name] = {}
            for c in _xml(z, path).iterfind(".//{*}sheetData/{*}row/{*}c"):
                addr = c.attrib["r"]
                require(re.fullmatch("[A-Z]+[1-9][0-9]*", addr) and addr not in cells
                        and c.find("{*}f") is None, "duplicate, invalid or formula cell")
                cells[addr] = (excel.cell_text if excel else _text)(c, strings)
    return sheets


def _table(sheets, name, fields):
    rows = {}
    for addr, value in sheets[name].items():
        col, number = re.fullmatch("([A-Z]+)([0-9]+)", addr).groups()
        rows.setdefault(int(number), {})[col] = value
    headers = [n for n, r in rows.items() if set(fields.values()) <= set(r.values())]
    require(len(headers) == 1, "no unique header")
    header = rows[headers[0]]
    columns = {}
    for key, label in fields.items():
        matches = [col for col, text in header.items() if text == label]
        require(len(matches) == 1, "ambiguous column")
        columns[key] = matches[0]
    for n, values in sorted(rows.items()):
        if n > headers[0] and any(values.get(c) for c in columns.values()):
            yield {k: dict(cell=f"{name}!{c}{n}", value=values.get(c) or None)
                   for k, c in columns.items()}


def _initial(row, checksum):
    require(nonempty(row["id"]["value"]), "missing observation id")
    value = row["value"]["value"]
    require(nonempty(value) and re.fullmatch(r"-?\d+(?:\.\d+)?", value), "bad measurement")
    return dict(source=BOOK.name, sha256=checksum, id=row["id"]["value"], cell=row["value"]["cell"],
                value=float(value) if "." in value else int(value), unit="nm")


def initial_inputs():
    sheets = read_sheets(workbook(), only="測定結果")
    return [_initial(r, SYNTHETIC) for r in _table(sheets, "測定結果", MEASURE)]


def lookup(sheets, checksum):
    rules = [dict(cell="測定結果!" + addr, text=text) for addr, text in sheets["測定結果"].items()
             if text.startswith("注記は")]
    require(len(rules) == 1 and rules[0]["text"].startswith(
        "注記はロット、資料版、注記記号の3項目で「注記台帳」と照合する。"), "unverified lookup rule")
    notes = list(_table(sheets, "注記台帳", NOTES))
    results = []
    seen = set()
    for m in _table(sheets, "測定結果", MEASURE):
        initial = _initial(m, checksum)
        require(initial["id"] not in seen, "duplicate observation")
        seen.add(initial["id"])
        keys = {k: m[k]["value"] for k in KEYS}
        candidates = [n for n in notes if n["lot"]["value"] == keys["lot"]]
        same = [n for n in candidates if n["mark"]["value"] == keys["mark"]]
        matches = [n for n in same if n["revision"]["value"] == keys["revision"]]
        if not all(map(nonempty, keys.values())):
            status = "missing_key"
        elif not same:
            status = "not_found"
        elif not matches:
            status = "revision_mismatch"
        elif len(matches) > 1:
            status = "conflict"
        elif not nonempty(matches[0]["quote"]["value"]):
            status = "not_found"
        else:
            status = "linked"
        note = matches[0]["quote"] if status == "linked" else {}
        row = dict(keys, id=initial["id"], cell=initial["cell"], value=initial["value"],
                   status=status, note=note.get("cell"), quote=note.get("value"))
        results.append(dict(row=row, measurement=m, rule=rules[0], sha256=checksum,
                            initial=initial, matches=matches, candidates=candidates, next=FOLLOW.get(status)))
    return results


def inspect_book(request=None, excel=None):
    data = workbook()
    results = lookup(read_sheets(data, excel), SYNTHETIC)
    require(workbook() == data, "workbook changed during read")
    if request is None:
        return results
    found = [e for e in results if canonical(e["initial"]) == canonical(request)]
    require(len(found) == 1, "unexpected measurement reference")
    return found[0]
