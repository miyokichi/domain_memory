"""Failure paths for the synthetic model validation gate."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import validate as gate


class VerificationTests(unittest.TestCase):
    def test_json_boundary_rejects_duplicate_keys_and_invalid_lines(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for path in ("lean-toolchain", "model/Domain.lean", "model/Main.lean"):
                (folder / Path(path).name).write_bytes((gate.ROOT / path).read_bytes())
            gate.lean(folder, "-o", "Domain.olean", "Domain.lean")
            for raw in (
                '{"category":"V-A","measured_diameter_nm":220,"measured_diameter_nm":190}',
                r'{"category":"V-A","c\u0061tegory":"V-B","measured_diameter_nm":210}',
                '{"category":"V-A",}', '{"category":', '{}{}', '[]',
            ):
                with self.subTest(raw=raw), self.assertRaises(ValueError):
                    gate.lean(folder, "--run", "Main.lean", data=raw + "\n")
            out = gate.lean(folder, "--run", "Main.lean", data='{}\n{"via":"表,{}"}\n')
            self.assertEqual(len(out.splitlines()), 2)

    def test_unfinished_proof_and_new_axiom_are_rejected(self):
        for bad, reason in (
            (b"theorem hole : False := by sorry", "sorry"),
            (b"set_option warningAsError false\ntheorem hidden : False := by sorry", "sorryAx"),
            (b"axiom unsupported : False", "axiom introduced"),
            (b"unsafe axiom unsupported : False", "axiom introduced"),
        ):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, reason):
                gate.predict(gate.MODEL.read_bytes() + b"\n" + bad + b"\n", [{}], verify=True)

    def test_failure_does_not_replace_model(self):
        with TemporaryDirectory() as temp:
            parent, draft, suite = (Path(temp) / n for n in ("old", "new", "suite"))
            parent.write_bytes(b"keep")
            draft.write_bytes(gate.MODEL.read_bytes())
            suite.write_text('[{"id":"bad","input":{},"expect":{}}]', encoding="utf-8")
            with (patch.multiple(gate, MODEL=parent, CANDIDATE=draft, SUITE=suite),
                  patch.object(sys, "argv", ["validate.py", "--candidate", "--adopt-demo"]),
                  redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "bad: got")):
                gate.main()
            self.assertEqual(parent.read_bytes(), b"keep")
            self.assertTrue(draft.exists())

    def test_empty_or_duplicate_cases_cannot_pass(self):
        for cases in ([], [{"id": "one"}, {"id": "one"}]):
            with self.assertRaisesRegex(ValueError, "empty suite or duplicate"):
                gate.check_cases(b"", cases)


class ReviewTests(unittest.TestCase):
    def test_previous_inputs_are_preserved_and_changed_expectations_are_explained(self):
        initial = dict(id="old", input={"code": 1}, expect={"status": "hold"})
        updated = dict(initial, expect={"status": "OK"})
        gate.check_regression([initial], [updated], {"old": "confirmed by a new source"})
        for rows, reasons in (
            ([], {}), ([dict(initial, input={"code": True})], {}), ([updated], {}),
            ([updated], {"old": "  "}), ([initial], {"old": "unused"}),
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                gate.check_regression([initial], rows, reasons)

    def test_reviewed_demo_and_failed_history_write(self):
        original = gate.MODEL.read_bytes()
        source = original + b"\n-- synthetic change\n"
        accepted = json.loads(gate.HISTORY.read_text(encoding="utf-8"))
        draft = dict(accepted[-1], id="test", status="reviewed-demo", before="revision",
                     model_sha256=sha256(source).hexdigest(), base_sha256=sha256(original).hexdigest())
        cases = json.loads(gate.SUITE.read_bytes())
        for fail in (True, False):
            with self.subTest(fail=fail), TemporaryDirectory() as tmp:
                folder = Path(tmp)
                parent, candidate, history = (folder / n for n in ("model", "draft", "record"))
                parent.write_bytes(original)
                candidate.write_bytes(source)
                history.write_text(json.dumps([*accepted, draft]), encoding="utf-8")
                replace = Path.replace

                def publish(file, dest):
                    if fail and dest == history:
                        raise PermissionError("read-only history")
                    return replace(file, dest)

                with (patch.multiple(gate, MODEL=parent, CANDIDATE=candidate, HISTORY=history),
                      patch.object(gate.subprocess, "check_output", side_effect=[
                          "revision", json.dumps(accepted), json.dumps(cases)]),
                      patch.object(Path, "replace", publish), redirect_stdout(StringIO())):
                    self.assertEqual(gate.review(original), accepted)
                    if fail:
                        with self.assertRaises(PermissionError):
                            gate.adopt(source, original, cases)
                        self.assertEqual(candidate.read_bytes(), source)
                        self.assertEqual(gate.review(original), accepted)
                    else:
                        gate.adopt(source, original, cases)
                        self.assertFalse(candidate.exists())
                self.assertEqual(parent.read_bytes(), original if fail else source)
                self.assertEqual(json.loads(history.read_bytes())[-1]["status"],
                                 "reviewed-demo" if fail else "accepted-demo")

    def test_declines_unreviewed_or_unlinked_changes(self):
        current = gate.MODEL.read_bytes()
        accepted = json.loads(gate.HISTORY.read_text(encoding="utf-8"))
        draft = dict(accepted[-1], id="test", status="reviewed-demo",
                     model_sha256=sha256(b"candidate").hexdigest(),
                     base_sha256=sha256(current).hexdigest())
        with TemporaryDirectory() as temp, patch.object(gate, "HISTORY", Path(temp) / "history"):
            def verify(**changes):
                gate.HISTORY.write_text(json.dumps([*accepted, dict(draft, **changes)]), encoding="utf-8")
                gate.review(b"candidate", current)

            verify()
            with (patch.object(gate.subprocess, "check_output",
                               side_effect=[draft["before"], json.dumps(accepted[:-1])]),
                  self.assertRaisesRegex(ValueError, "accepted history changed")):
                gate.adopt(b"candidate", current, [])
            for changes in (
                dict(status="proposed"), dict(evidence={}), dict(scope=""), dict(validation=[]),
                dict(base_sha256="stale"), dict(model_sha256="changed"),
                dict(evidence={"documents/A.md": "changed"}),
                dict(evidence={"../README.md": "invalid"}),
            ):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    verify(**changes)
