"""Simulated human console only in this test process. No live provider."""
import io
import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "home_dialog.py"
PYTHON = [sys.executable, "-B", "-I", "-S", "-X", "utf8"]
sys.path.insert(0, str(ROOT))


class DialogTests(unittest.TestCase):
    def demo(self, phrase):
        p = subprocess.run([*PYTHON, __file__, "--fixture", phrase], cwd=ROOT,
                           text=True, encoding="utf-8", capture_output=True, timeout=140)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        out = p.stdout
        self.assertEqual(out.count("回答を1回"), 1)
        self.assertLess(out.index("A01 は保留"), out.index("回答を1回"))
        for s in ["測定結果!E3", "測定結果!E4", "注記台帳!D3", "対象Viaの底部で測定した平均値。",
                  "TEST-31", "SYN-A01", "資料版 1", "上部", "底部", "201 nm", "下限 200 nm"]:
            self.assertIn(s, out.split("回答を1回")[0])
        for s in ["再開", "A02（TEST-32） UNKNOWN", "A03（TEST-33） UNKNOWN",
                  "推論 0", "通信 0", "一時DBを削除"]:
            self.assertIn(s, out)
        return out

    def test_bottom(self):
        out = self.demo("このケースは底部")
        self.assertIn("A01 のみ", out)
        self.assertIn("OK 測定結果!E4 201 nm", out)
        self.assertIn("余裕 +1 nm", out)

    def test_unknown(self):
        out = self.demo("分からない")
        self.assertIn("記憶の追加なし", out)
        self.assertIn("A01 UNKNOWN", out)
        self.assertNotIn("余裕", out)

    def test_top(self):
        self.assertIn("OK 測定結果!E3", self.demo("このケースは上部。"))

    def test_ambiguous(self):
        from home_dialog import choice
        for phrase in ("", "底部ではない", "このケースは底部？", "今後すべて底部", "上部か底部", "分からない"):
            self.assertIsNone(choice(phrase))

    def test_pipe_is_not_a_human(self):
        p = subprocess.run([*PYTHON, str(ENTRY)], input="このケースは底部\n", text=True,
                           encoding="utf-8", capture_output=True, timeout=10)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("対話端末", p.stderr)
        self.assertNotIn("再開", p.stdout)

    def test_bound_to_source_and_snapshot(self):
        import home_dialog as ui
        db = ui.db
        with ui.temporary_profile() as name:
            with db.session(name) as c:
                db.register(c, ["A01", "A02"])
                r = db.answer(c, ui.TASK)
                ui.record(c, r, "B")
            with db.session(name) as c:
                self.assertEqual(db.knowledge(c)[0], db.initial())
                self.assertIsNone(ui.recall(c, "A02")["numeric"])
                self.assertTrue(ui.recall(c, "A01")["grounded"])
                db.change(c, "revise", "PBN1", "202")
                self.assertIsNone(ui.recall(c, "A01")["numeric"])

    def test_stale_or_duplicate_reply(self):
        import home_dialog as ui
        db = ui.db
        with ui.temporary_profile() as name, db.session(name) as c:
            db.register(c, ["A01"])
            r = db.answer(c, ui.TASK)
            ui.record(c, r, "B")
            with self.assertRaises(ValueError):
                ui.record(c, r, "T")
            other = db.answer(c, ui.TASK)
            db.change(c, "confirm", "PBN1", "T")
            with self.assertRaises(ValueError):
                ui.record(c, other, "B")

    def test_replaced_source_fails_closed(self):
        import home_dialog as ui
        db = ui.db
        with ui.temporary_profile() as name, db.session(name) as c:
            db.register(c, ["A01"])
            r = db.answer(c, ui.TASK)
            c.execute("update docs set data=? where id='A01'", (db.synthetic("A02"),))
            with self.assertRaisesRegex(ValueError, "changed workbook"):
                ui.record(c, r, "B")
            self.assertEqual(len(db.history(c)), 1)

    def test_no_fact_for_uncertain_reply(self):
        import home_dialog as ui
        with ui.temporary_profile() as name:
            with patch("builtins.input", return_value="分からない") as prompt, \
                    patch("sys.stdout", io.StringIO()):
                ui.dialogue(name)
            prompt.assert_called_once()
            with ui.db.session(name) as c:
                self.assertEqual(ui.db.knowledge(c)[0], ui.db.initial())
                self.assertEqual(len(ui.db.history(c)), 1)
                self.assertNotIn("case_only", ui.db.history(c, 1))
        self.assertFalse((ui.db.BASE / name).exists())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fixture"]:
        reply = io.StringIO(sys.argv[2] + "\n")
        sys.argv = [str(ENTRY)]
        with patch.object(sys, "stdin", reply), patch.object(reply, "isatty", return_value=True), \
                patch.object(sys.stdout, "isatty", return_value=True):
            runpy.run_path(str(ENTRY), run_name="__main__")
    else:
        unittest.main()
