"""Development fixtures only. No formal inputs."""
import unittest
from case_dev_4d import example, generate
from case_sources_4d import observe


class Sources(unittest.TestCase):
    def book(self, spec):
        return observe(generate(spec))

    def test_exact_joins_and_quotes(self):
        book = self.book(example("P01"))
        self.assertEqual([r["role"] for r in book["references"]], ["設計値","ターゲット","規定下限表示"])
        self.assertEqual(len(book["measurements"]), 2)
        for r in book["measurements"]:
            n = r["notes"][0]
            self.assertEqual(r["key"], n["key"])
            self.assertEqual(n["raw"][slice(*n["span"])], n["quote"])
            self.assertEqual(r["sha256"], book["source_sha256"])
            self.assertNotEqual(r["cell"], r["unit_cell"])
            self.assertTrue(n["cell"].startswith("注記台帳!"))

    def test_layout_and_identity(self):
        a = example("P01")
        first = self.book(a)["measurements"]
        a["reverse"] = True
        second = self.book(a)["measurements"]
        self.assertEqual(first[0]["position"],second[-1]["position"])
        self.assertNotEqual(first[0]["cell"], second[-1]["cell"])
        a["reverse"] = False
        a["meta"]["source_id"] = "dev-other"
        changed = self.book(a)["measurements"][0]
        self.assertEqual(changed["cell"],first[0]["cell"])
        self.assertNotEqual(changed["id"],first[0]["id"])

    def test_wrong_revision_lot_missing_and_conflict(self):
        for key,val,why in [(1,"2","stale"),(0,"another","missing"),(3,"別Viaの上部で測定した平均値。","wrong_target")]:
            a = example("P01")
            a["notes"][0][key] = val
            self.assertEqual(self.book(a)["measurements"][0]["status"],why)
        a = example("P01")
        a["notes"].append(a["notes"][0][:3]+["対象Viaの底部で測定した平均値。"])
        self.assertEqual(self.book(a)["measurements"][0]["status"],"conflict")

    def test_damaged(self):
        with self.assertRaises(Exception):
            observe(b"broken")
