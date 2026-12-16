"""Minimal OOXML fragments for the synthetic inspection adapter, no production files."""
from io import BytesIO
import unittest
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.inspection_xlsx import MAX_BYTES, NS, read_inspections


WORKBOOK = (
    f'<workbook xmlns="{NS[1:-1]}" xmlns:r="http://schemas.openxmlformats.org/'
    'officeDocument/2006/relationships"><sheets>'
    '<sheet name="合成" r:id="rId2"/></sheets></workbook>'
)
RELS = '<Relationships><Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>'


def table(rows, *, prefix="", suffix="", workbook=WORKBOOK, rels=RELS, extra=None, hide_row=None):
    def cell(ref, value):
        if isinstance(value, str):
            return f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
        if isinstance(value, tuple):
            return value[0]
        return f'<c r="{ref}"><v>{value}</v></c>'

    items = []
    for i, row in enumerate(rows, 1):
        cells = "".join(cell(f"{col}{i}", v) for col, v in zip("ABCDEFGHI", row) if v is not None)
        hidden = ' hidden="1"' if i == hide_row else ""
        items.append(f'<row r="{i}"{hidden}>{cells}</row>')
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet2.xml", f'<worksheet xmlns="{NS[1:-1]}">{prefix}'
                   f'<sheetData>{"".join(items)}</sheetData>{suffix}</worksheet>')
        for path, data in (extra or {}).items():
            z.writestr(path, data)
    return output.getvalue()


class InspectionTests(unittest.TestCase):
    def test_parent_headers_and_missing_value_do_not_fill_across_cells(self):
        records = read_inspections(table([
            [None, "合成票"], [],
            [None, None, None, "設計", "加工後実測"],
            [None, "Via", "区分", "CD (nm)", "CD（nm）", "判定"],
            [None, "demo", "V-A", 300, 199, "OK"],
            [None, "other", "V-B", 202, None, "NG"],
        ]))
        self.assertEqual(records[0], {
            "sheet": "合成", "row": 5,
            "input": {"via": "demo", "category": "V-A", "design_diameter_nm": 300,
                      "measured_diameter_nm": 199},
            "cells": {"via": "B5", "category": "C5", "design_diameter_nm": "D5",
                      "measured_diameter_nm": "E5"}})
        self.assertNotIn("measured_diameter_nm", records[1]["input"])
        self.assertEqual(records[1]["cells"]["measured_diameter_nm"], "E6")

    def test_upper_header_anchor_and_vertical_merge(self):
        records = read_inspections(table([
            ["ID", "検査区分", "実測", "設計"],
            [None, None, "CD [nm]", "CD(nm)"],
            ["item", "V-A", 199, 300],
        ], suffix='<mergeCells><mergeCell ref="A1:A2"/></mergeCells>'))
        self.assertEqual(records[0]["input"]["measured_diameter_nm"], 199)
        self.assertEqual(records[0]["cells"]["measured_diameter_nm"], "C3")

    def test_explicit_unit_unknown_unit_and_decimal_token(self):
        rows = read_inspections(table([
            ["実測径", "単位", "設計径 (nm)", "検査区分", "識別名"],
            [212, "nm", 230, "V-B", "a"],
            [215, None, 240, "V-A", "b"],
            [220.0, "um", 220, None, "c"],
            ["225", None, 210, "V-A", "d"],
        ]))
        self.assertEqual(rows[0]["input"]["unit"], "nm")
        self.assertNotIn("unit", rows[1]["input"])
        self.assertEqual(rows[1]["input"]["measured_diameter"], 215)
        self.assertIsInstance(rows[2]["input"]["measured_diameter"], float)
        self.assertNotIn("category", rows[2]["input"])
        self.assertEqual(rows[3]["input"]["measured_diameter"], "225")

    def test_shared_strings_and_numeric_formats(self):
        strings = (f'<sst xmlns="{NS[1:-1]}"><si><r><t>試</t></r><r><t>料</t></r>'
                   '<rPh sb="0" eb="2"><t>シリョウ</t></rPh><phoneticPr fontId="1"/></si></sst>')
        styles = (f'<styleSheet xmlns="{NS[1:-1]}"><numFmts>'
                  '<numFmt numFmtId="171" formatCode="#,##0"/></numFmts>'
                  '<cellXfs><xf numFmtId="171"/></cellXfs></styleSheet>')
        rows = [["Via", "区分", "実測径(nm)"], [('<c r="A2" t="s"><v>0</v></c>',),
                                        ('<c r="B2" t="str"><v>V-A</v></c>',), 211]]
        records = read_inspections(table(rows, extra={"xl/sharedStrings.xml": strings, "xl/styles.xml": styles}))
        self.assertEqual(records[0]["input"]["via"], "試料")
        self.assertEqual(records[0]["input"]["category"], "V-A")
        with self.assertRaisesRegex(ValueError, "unsupported_number_format"):
            read_inspections(table(rows, extra={"xl/sharedStrings.xml": strings,
                                                "xl/styles.xml": styles.replace("#,##0", "yyyy/mm/dd")}))

    def test_unknown_cd_forces_hold_and_design_never_supplies_a_measurement(self):
        for unknown in ("CD (nm)", "径", "CD"):
            row, = read_inspections(table([["ID", "区分", unknown, "設計径 (nm)"], ["a", "V-A", 210, 230]]))
            self.assertEqual(row["hold_reason"], "ambiguous_measurement")
            self.assertNotIn("measured_diameter_nm", row["input"])
            self.assertNotIn("measured_diameter", row["input"])

    def test_no_flat_measurement_under_an_unrelated_parent(self):
        head = ["Via", "区分", "実測径 (nm)"]
        for parent in ("設計", "設計径 (nm)", "目標", "単位 μm"):
            with self.subTest(parent=parent), self.assertRaisesRegex(ValueError, "conflicting_header"):
                read_inspections(table([[None, None, parent], head, ["v", "V-A", 230]]))
        with self.assertRaisesRegex(ValueError, "ambiguous_merged_header"):
            read_inspections(table([[None, "設計"], head, ["v", "V-A", 230]],
                                   suffix='<mergeCells><mergeCell ref="B1:C1"/></mergeCells>'))
        with self.assertRaisesRegex(ValueError, "conflicting_header"):
            read_inspections(table([[None, None, "実測", "設計"], ["Via", "区分", "CD", "単位"],
                                    ["v", "V-A", 230, "nm"]]))

    def test_empty_cells_neither_inherit_units_nor_replace_measurements(self):
        rows = read_inspections(table([
            ["ID", "区分", "実測径", "単位", "設計径 (nm)"],
            ["a", "V-A", 211, "nm", 234],
            ["b", "V-A", 212, "", 234],
            ["c", "V-A", "　", "nm", 234],
            ["d", "V-B", ('<c r="C5" t="str"><v/></c>',), "nm", 234],
            ["e", "V-B", ('<c r="C6" t="inlineStr"/>',), "nm", 234],
        ]))
        self.assertNotIn("unit", rows[1]["input"])
        self.assertNotIn("measured_diameter_nm", rows[1]["input"])
        for row in rows[2:]:
            self.assertNotIn("measured_diameter", row["input"])
            self.assertEqual(row["cells"]["measured_diameter"], "C" + str(row["row"]))
        row, = read_inspections(table([["ID", "区分", "実測径 (nm)", "単位"], ["a", "V-A", 212, "μm"]]))
        self.assertEqual(row["input"]["unit"], "μm")  # retain both declarations for Lean
        self.assertEqual(row["input"]["measured_diameter_nm"], 212)

    def test_hidden_formats_never_contribute_to_a_decision(self):
        styles = (f'<styleSheet xmlns="{NS[1:-1]}"><numFmts>'
                  '<numFmt numFmtId="180" formatCode=";;;"/></numFmts>'
                  '<cellXfs><xf numFmtId="0"/><xf numFmtId="180"/></cellXfs></styleSheet>')
        head = ["ID", "区分", "実測径 (nm)"]
        for row, prefix in (
            (["a", "V-A", ('<c r="C2" s="1"><v>210</v></c>',)], ""),
            (["a", ('<c r="B2" s="1" t="str"><v>V-A</v></c>',), 210], ""),
            (["a", "V-A", 210], '<cols><col min="3" max="3" style="1"/></cols>'),
            (["a", "V-A", 210], '<conditionalFormatting sqref="C2"/>'),
        ):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                read_inspections(table([head, row], prefix=prefix, extra={"xl/styles.xml": styles}))

    def test_broken_xml_or_archive_is_an_error(self):
        head = ["ID", "区分", "実測径 (nm)"]
        for raw in (
            '<c r="C2"><v>220<v>200</v></v></c>',
            '<c r="C2"><v>220</v>200</c>',
            '<c r="C2"><v>220</v><other/></c>',
            '<c r="C2"><v>220</c>',
            '<c r="C2" t="inlineStr"><is><t>22</t><t>0</t></is></c>',
            '<c r="C2" t="s"><v>0</v></c>',
            '<c r="C2" t="e"/>',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                read_inspections(table([head, ["a", "V-A", (raw,)]]))
        with self.assertRaisesRegex(ValueError, "invalid_xlsx"):
            read_inspections(table([head, ["a", "V-A", 210]])[:-15])

    def test_structural_failures_reject_the_whole_file(self):
        head = ["ID", "区分", "実測径(nm)"]
        good = [head, ["a", "V-A", 211]]
        for data in (
            b"invalid", b"0" * (MAX_BYTES + 1), table([]), table([head]),
            table([head + ["実測径"], ["a", "V-A", 210, 199]]),
            table([head + ["区分"], ["a", "V-A", 210, "V-B"]]),
            table(good + [["a", "V-A", 212]]), table(good + [[None, "V-A", 212]]),
            table([head] + [[str(i), "V-B", 201] for i in range(51)]),
            table(good + [["b", "V-B", ('<c r="C3"><f>1</f><v>212</v></c>',)]]),
            table(good + [["b", "V-B", ('<c r="C3"><v>210</v><v>199</v></c>',)]]),
            table(good + [["b", "V-A", ('<c r="A3"><v>201</v></c>',)]]),
            table(good + [["b", "V-A", 210, 225]]),
            table([[None, None, "設計"]] + good),
            table(good, hide_row=2),
            table(good, suffix='<mergeCells><mergeCell ref="A2:B2"/></mergeCells>'),
            table(good, prefix='<cols><col min="1" max="3" hidden="1"/></cols>'),
            table(good, workbook=WORKBOOK.replace("<sheet ", '<sheet state="hidden" ')),
            table(good, workbook=WORKBOOK.replace("</sheets>", "<sheet/></sheets>")),
            table(good, workbook='<!DOCTYPE workbook>' + WORKBOOK),
            table(good, rels=RELS.replace("/xl/worksheets/", "../")),
            table(good, extra={"xl/vbaProject.bin": b"fake"}),
            table(good, extra={"large": b"x" * (MAX_BYTES * 4)}),
        ):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                read_inspections(data)
