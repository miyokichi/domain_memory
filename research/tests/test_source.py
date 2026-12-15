"""D1-D2 synthetic source experiments."""
from copy import deepcopy
import hashlib
from io import BytesIO
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from source_reader import BOOK, read_sheets, inspect_book, lookup
from source_meaning import definitions, extract_rows, fixed, literal, transfer


class MeaningTests(unittest.TestCase):
    def setUp(self):
        self.rows = [e["row"] for e in inspect_book()]
        self.frozen = definitions()

    def test_transfer_isolated_and_held_rows_excluded(self):
        seen = []
        def provider(prompt):
            seen.append(prompt)
            return fixed(prompt)
        rows, log = extract_rows(self.rows, self.frozen, provider)
        self.assertEqual(len(seen), 8)
        for p in seen:
            self.assertEqual(set(p), {"text", "version", "definitions"})
        self.assertTrue(all("features" not in r for r in rows[8:]))
        self.assertEqual(rows[4]["features"]["X1"][:2], ["novel", "中央部"])
        self.assertEqual(rows[5]["features"]["X2"][:2], ["novel", "中央値"])
        self.assertEqual(rows[6]["features"]["X1"], ["unknown", None, None])
        self.assertEqual(rows[7]["features"]["X2"], ["unknown", None, None])
        self.assertTrue(all(e["verified"][0].get("reason") for e in log))
        baseline, _ = extract_rows(self.rows, self.frozen, literal)
        self.assertEqual(baseline[6]["features"]["X1"][0], "known")
        self.assertEqual(baseline[4]["features"]["X1"][0], "unknown")

    def test_bad_quote_and_ambiguous_span(self):
        row = deepcopy(self.rows[0])
        raw = fixed(dict(text=row["quote"]))
        row["quote"] *= 2
        result = transfer(self.frozen, row, lambda p: raw)
        self.assertTrue(all(v["status"] == "unknown" for v in result))
        raw["X1"]["quote"] = "原文にない"
        with self.assertRaises(ValueError):
            transfer(self.frozen, row, lambda p: raw)

    def test_invalid_response_never_scored_as_unknown(self):
        for provider, kind in ((lambda p: "{}", "format"), (lambda p: 1/0, "execution")):
            rows, log = extract_rows(self.rows, self.frozen, provider)
            self.assertEqual(len(rows), 12)
            self.assertNotIn("features", rows[0])
            self.assertEqual(log[0]["error"], kind)

    def test_replay_requires_same_prompt_and_saved_response(self):
        from source_meaning import replay
        rows, log = extract_rows(self.rows, self.frozen, fixed)
        self.assertEqual(extract_rows(self.rows, self.frozen, replay(log))[0], rows)
        log[0]["response"]["X1"]["value"] = "mutated"
        with self.assertRaises(ValueError):
            replay(log)


class ReaderTests(unittest.TestCase):
    def test_lineage_and_keys(self):
        before = hashlib.sha256(BOOK.read_bytes()).hexdigest()
        rows = inspect_book()
        self.assertEqual(len(rows), 12)
        self.assertEqual(before, hashlib.sha256(BOOK.read_bytes()).hexdigest())
        a, b, c = rows[:3]
        self.assertEqual(a["sha256"], before)
        self.assertEqual(a["row"]["value"], b["row"]["value"])
        self.assertNotEqual(a["row"]["quote"], b["row"]["quote"])
        self.assertEqual(b["row"]["mark"], c["row"]["mark"])
        self.assertNotEqual(b["row"]["quote"], c["row"]["quote"])
        self.assertEqual(a["row"]["note"], "注記台帳!E16")
        self.assertEqual(a["measurement"]["mark"]["cell"], "測定結果!G9")
        self.assertEqual(a["rule"]["cell"], "測定結果!B5")
        self.assertEqual(a["matches"][0]["revision"]["cell"], "注記台帳!C16")
        self.assertNotIn("mark", a["initial"])
        self.assertNotIn("quote", a["initial"])

    def test_holds_are_not_guesses(self):
        rows = inspect_book()
        held = {e["row"]["status"]: e for e in rows if e["row"]["status"] != "linked"}
        self.assertEqual(set(held), {"revision_mismatch", "not_found", "conflict", "missing_key"})
        self.assertEqual(len(held["conflict"]["matches"]), 2)
        self.assertTrue(held["revision_mismatch"]["candidates"])
        for e in held.values():
            self.assertIsNone(e["row"]["note"])
            self.assertIsNone(e["row"]["quote"])
            self.assertTrue(e["next"])

    def test_actual_xlsx_column_row_and_sheet_order(self):
        buf = BytesIO()
        with ZipFile(BOOK) as original, ZipFile(buf, "w") as copy:
            for name in original.namelist():
                data = original.read(name)
                if name.startswith("xl/worksheets/"):
                    root = ET.fromstring(data)
                    for row in root.iterfind(".//{*}row"):
                        num = row.get("r")
                        if num in ("9", "10"):
                            num = "9" if num == "10" else "10"
                            row.set("r", num)
                        for c in row:
                            col = c.get("r")[0]
                            c.set("r", {"F": "E", "E": "F"}.get(col, col) + num)
                    data = ET.tostring(root)
                if name == "xl/workbook.xml":
                    root = ET.fromstring(data)
                    sheets = root.find("{*}sheets")
                    sheets[:] = reversed(sheets[:])
                    data = ET.tostring(root)
                copy.writestr(name, data)
        records = lookup(read_sheets(buf.getvalue()), "derived")
        first = next(e["row"] for e in records if e["row"]["id"] == "M21")
        self.assertEqual((first["cell"], first["value"], first["note"]),
                         ("測定結果!E10", 205, "注記台帳!F16"))

    def test_ambiguous_rule_and_formula_rejected(self):
        sheets = read_sheets(BOOK.read_bytes())
        sheets["測定結果"]["B5"] = "同じ記号だけで照合"
        with self.assertRaises(ValueError):
            lookup(sheets, "derived")
        buf = BytesIO()
        with ZipFile(BOOK) as original, ZipFile(buf, "w") as copy:
            for name in original.namelist():
                data = original.read(name)
                if name.startswith("xl/worksheets/"):
                    data = data.replace(b"<x:v>205</x:v>", b"<x:f>1+1</x:f><x:v>205</x:v>")
                copy.writestr(name, data)
        with self.assertRaises(ValueError):
            read_sheets(buf.getvalue())

    def test_request_cannot_substitute_design_cell_or_workbook(self):
        initial = inspect_book()[0]["initial"]
        for key, value in (("cell", "測定結果!E9"), ("source", "../x.xlsx"), ("value", 240),
                           ("sha256", "invalid")):
            with self.assertRaises(ValueError):
                inspect_book(dict(initial, **{key: value}))
