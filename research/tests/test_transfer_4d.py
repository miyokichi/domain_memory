"""Only hand-written lab examples. Never open any release input."""
import base64
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
import transfer_4d as t
from phase4_io import read, hashed, reduced_env
from s0_4d_excel import inspect_xlsx, tables
from s0_4d_judge import index_rows
from score_4d import read_bundle, THEME

LAB = b"LAB_X PAN1 ta217 ba0.1940\nLAB_Y JBR2 bm140! ta0.189~ ?m232\nLAB_Z UAN2 ta217 ba0.1940\n"


class Transfer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.fit = t.parents()
        self.src = self.base/"lab.txt"
        self.src.write_bytes(LAB)

    def generate(self, i):
        value, proof = t.generate(t.records(LAB, 3)[i], self.fit)
        self.assertTrue(proof["exited"])
        return value, base64.b64decode(value["original"]), base64.b64decode(value["view"])

    def test_allowlist(self):
        for bad in [LAB+b"\n", LAB.replace(b"LAB_Z", b"lab_x"), LAB.replace(b"217", b"217 answer"),
                    LAB.replace(b"PAN1", b"PAN*"), LAB.replace(b"?m", b"../"),
                    LAB.replace(b"?m232", b"?m232!"), LAB.replace(b"LAB_X", b"../file")]:
            with self.assertRaises(ValueError):
                t.records(bad, 3)
        with self.assertRaises(ValueError):
            t.records(LAB, 22)

    def test_both_layouts(self):
        for i in (0, 1):
            g, raw, view = self.generate(i)
            with ZipFile(BytesIO(raw)) as a, ZipFile(BytesIO(view)) as b:
                self.assertEqual(len(a.namelist()), 7)
                self.assertEqual(a.namelist(), b.namelist())
                self.assertEqual([s for s in a.namelist() if a.read(s)!=b.read(s)], ["xl/worksheets/sheet1.xml"])
            original = tables(raw)
            sheets = tables(view)
            self.assertEqual(list(r["A"][0] for r in original["案件"].values()),
                "case_id source_id source_revision lot_id product process line purpose family format_revision mode head effective_date".split())
            self.assertEqual(len(sheets["案件"]), 14)
            self.assertEqual(g["desc"]["meta"]["knowledge_as_of"], "")
            self.assertEqual({r["A"][0]:r["B"][0] for r in sheets["案件"].values()},g["desc"]["meta"])
            self.assertEqual(set(sheets),{"案件","測定結果","注記台帳"})
            self.assertEqual(set(g["desc"]),{"meta","measurements","file"})
            self.assertEqual(len(sheets["測定結果"]), 6+i)
            self.assertEqual(len(sheets["注記台帳"]), 3+i)
            header, *rows = sheets["測定結果"].values()
            self.assertEqual([r[0] for r in header.values()], [
                "ロット 資料版 役割 項目 値 単位 注記記号", "注記記号 単位 項目 ロット 役割 資料版 値"][i].split())
            self.assertEqual([r["C" if not i else "E"][0] for r in rows],
                ["設計値 実測 実測 ターゲット 規定下限表示", "規定下限表示 ターゲット 実測 実測 実測 設計値"][i].split())
            self.assertEqual([r["G" if i else "E"][0] for r in rows],
                             ["240 217 0.1940 220 200","200 220 232 0.189 140 240"][i].split())
            notes = list(sheets["注記台帳"].values())[1:]
            pairs = [(r["C"][0],r["D"][0]) for r in notes]
            self.assertEqual(pairs,sorted(pairs))
            self.assertEqual({r["B"][0] for r in notes},{"0","1"} if i else {"1"})
            self.assertTrue(all(set(r)==set("ABCDEFG") for r in rows))
            self.assertTrue(all(set(r)==set("ABCD") for r in notes))
            self.assertEqual(g["ledger"], [["測定結果!E3","測定結果!E4"],
                                           ["測定結果!G6","測定結果!G5","測定結果!G4"]][i])
            logical = inspect_xlsx(view,g["desc"],g["ledger"],THEME)["logical"]
            self.assertEqual([r["status"] for r in logical], [["ok","ok"],["conflict","stale","missing"]][i])
            self.assertEqual(logical[1]["value"], ["0.1940","0.189"][i])
            self.assertEqual(logical[1]["unit"], "µm")
            self.assertEqual(logical[0]["mark"], sha256([b"LAB_X|1",b"LAB_Y|1"][i]).hexdigest()[:12])
            self.assertEqual(view,self.generate(i)[2])

    def test_sheet_order_and_error_preservation(self):
        g, _, view = self.generate(0)
        buf = BytesIO()
        with ZipFile(BytesIO(view)) as a, ZipFile(buf,"w") as b:
            for name in a.namelist():
                data = a.read(name)
                if name=="xl/workbook.xml":
                    root = ET.fromstring(data)
                    root[0][:] = list(reversed(root[0]))
                    data = ET.tostring(root,encoding="utf-8")
                b.writestr(name,data)
        for n, data in enumerate((view,buf.getvalue(),b"corrupt")):
            out = t.project(self.fit,g["desc"],data,sha256(data).hexdigest(),"V0","D")
            t.save_attempt(self.base,n,out)
        rows = [read(self.base/f"{i:04}.json")["prediction"] for i in range(3)]
        self.assertEqual(rows[0]["numeric"]["result"], "NG")
        self.assertEqual(rows[0]["numeric"],rows[1]["numeric"])
        self.assertEqual(rows[0]["selected_cell"],rows[1]["selected_cell"])
        self.assertEqual(rows[2]["execution_status"], "error")
        with self.assertRaises(FileExistsError):
            t.save_attempt(self.base,2,out)
        out["audit"]["reads"].append("canary")
        with self.assertRaises(ValueError):
            t.audit(out["audit"],self.fit["worker"],{},out["prediction"])

    def test_unlisted_file_stops_isolated_process(self):
        (self.base/"phase4_io.py").write_bytes((ROOT/"phase4_io.py").read_bytes())
        (self.base/"input.json").write_bytes(b"{}")
        r = subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","phase4_io.py","case_worker_4d",
                            "input.json","phase4_io.py"],cwd=self.base,env=reduced_env(self.base),
                            stdin=subprocess.DEVNULL,capture_output=True,timeout=15)
        self.assertNotEqual(r.returncode,0)
        self.assertIn(b"unexpected input",r.stderr)
        self.assertFalse(r.stdout)

    def test_wrong_hash_no_retry(self):
        with self.assertRaises(ValueError):
            t.execute(self.base,self.src,"0"*64,3,"mock")
        self.assertTrue((self.base/"transfer"/"failure.json").exists())
        with self.assertRaises(FileExistsError):
            t.execute(self.base,self.src,hashed(self.src),3,"mock")
        self.assertFalse((self.base/"prediction_seal.json").exists())

    def test_complete_mock_bundle(self):
        info = t.execute(self.base,self.src,hashed(self.src),3,"mock")
        self.assertEqual(info["failed"],0)
        self.assertEqual(info["rows"],90)
        self.assertEqual(info,read(self.base/"prediction_seal.json"))
        for name,h in info["files"].items():
            self.assertEqual(hashed(self.base/name),h)
        manifest = self.base/"transfer"/"bundle"/"manifest.json"
        args = SimpleNamespace(manifest=manifest,manifest_sha256=hashed(manifest),program_sha256=t.S0)
        cases, books, mapping, raw = read_bundle(args,t.FIT)
        pins = {}
        for c in cases:
            cid = c["meta"]["case_id"]
            pins[cid] = inspect_xlsx(base64.b64decode(books[c["file"]]),c,mapping[cid],THEME)["sha256"]
        rows = t.parse(raw)["rows"]
        indexed = index_rows(rows,pins,self.fit["snapshots"],self.fit["policies"])
        self.assertEqual(len(indexed),90)
        summary = read(self.base/"transfer"/"structure.json")
        self.assertEqual(summary["distinct_observed_structures"],2)
        self.assertEqual(summary["rows"][0]["other_cases_same_structure"],1)
        self.assertTrue(summary["rows"][0]["same_rule_new_values"])
        self.assertTrue(all(j["source_refs"]["document_knowledge_as_of"]=="" for j in rows))
        self.assertTrue(all(j["source_refs"]["knowledge_as_of"]==j["knowledge_stage"] for j in rows))
        self.assertTrue(all(indexed[v,p,"LAB_Y"]["numeric"] is None for v,p,_ in indexed))
        self.assertEqual(len(read(self.base/"transfer"/"audit.json")["jobs"]),90)
        print("mock_prediction_seal",hashed(self.base/"prediction_seal.json"))


if __name__=="__main__":
    unittest.main()
