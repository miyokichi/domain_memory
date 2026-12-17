"""Local material intake. No tool takes a path, URL or directory."""
from pathlib import Path

from scripts.table_xlsx import MAX_BYTES, NS, read_sheet
from .common import Problem, encode, require, text

ROOT = Path(__file__).resolve().parents[2]
SUFFIXES = (".txt", ".md", ".csv", ".tsv", ".json", ".xlsx")


def _sheet(data):
    name, root, rows = read_sheet(data)
    require(rows, "empty_sheet")
    lines = ["シート " + name]
    for merge in root.iter(NS + "mergeCell"):
        lines.append("結合セル " + merge.attrib["ref"])
    for i, row in rows.items():
        cells = sorted(row, key=lambda col: (len(col), col))
        lines.append("\t".join(f"{col}{i}={encode(row[col])}" for col in cells))
    return "\n".join(lines)


def read_material(path):
    path = Path(path)
    suffix = path.suffix.lower()
    require(suffix in SUFFIXES, "unsupported_file", " ".join(SUFFIXES))
    resolved = path.resolve()
    require(not any(resolved.is_relative_to(ROOT / block) for block in
                    ("research", "examples/v02/final")), "isolated_area")
    require(path.is_file(), "file_required")
    with path.open("rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    require(len(data) <= MAX_BYTES, "file_too_large")
    if suffix == ".xlsx":
        try:
            body = _sheet(data)
        except Problem:
            raise
        except (ValueError, LookupError, OverflowError) as exc:
            raise Problem("unsupported_xlsx", "1枚の可視シート、数式なしの表が必要です") from exc
    else:
        try:
            body = data.decode("utf-8-sig")
        except UnicodeError as exc:
            raise Problem("utf8_required") from exc
    body = body.replace("\r\n", "\n").replace("\r", "\n").strip()
    return text(path.name, "title", 200), text(body, "text", 64000)


def receive(domain, paths):
    # Validate every selection before adding any material from a file picker.
    materials = [read_material(path) for path in paths]
    return [(name, domain.source(name, body)["id"]) for name, body in materials]
