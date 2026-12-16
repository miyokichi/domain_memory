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
            for changes in (
                dict(status="proposed"), dict(evidence={}), dict(scope=""), dict(validation=[]),
                dict(base_sha256="stale"), dict(model_sha256="changed"),
                dict(evidence={"documents/A.md": "changed"}),
                dict(evidence={"../README.md": "invalid"}),
            ):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    verify(**changes)
