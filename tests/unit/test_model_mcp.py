"""Protocol, independent deployment, and fail-closed execution of the Lean MCP adapter."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import model_mcp as server


def request(identifier, method, **params):
    payload = {"jsonrpc": "2.0", "method": method, "params": params}
    if identifier is not None:
        payload["id"] = identifier
    return json.dumps(payload, ensure_ascii=False)


def exchange(directory, lines):
    program = directory / "scripts/model_mcp.py"
    config = subprocess.check_output(
        [sys.executable, "-B", str(program), "--config"], encoding="utf-8", cwd=directory.parent)
    entry = json.loads(config)["mcpServers"]["domain_model"]
    assert entry["require_confirmation"] and Path(entry["cwd"]) == directory
    output = subprocess.run([entry["command"], *entry["args"]], input="\n".join(lines) + "\n",
                            cwd=entry["cwd"], env={**os.environ, **entry.get("env", {})},
                            text=True, encoding="utf-8", capture_output=True, timeout=200, check=True)
    return [json.loads(line) for line in output.stdout.splitlines()]


class ModelServerTests(unittest.TestCase):
    def test_independent_snapshot_and_evidence_guard(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "合成 demo"
            server.export_runtime(root)
            with self.assertRaises(FileExistsError):
                server.export_runtime(root)
            self.assertEqual({p.name for p in root.iterdir()},
                             {"scripts", "model", "lean-toolchain", "hypotheses", "evidence", "examples",
                              "tests", "README.md", "docs", "DomainMemory.cmd"})
            self.assertEqual([p.name for p in (root / "hypotheses").iterdir()], ["changes.json"])
            rows = [
                {"via": "試験1", "category": "V-A", "measured_diameter_nm": 209},
                {"category": "V-B", "measured_diameter_nm": 209},
                {"category": "V-A", "design_diameter_nm": 300},
                {"category": "V-A", "measured_diameter_nm": [200, 210]},
                {"category": "V-A", "measured_diameter": 220},
                {"category": "V-A", "measured_diameter_nm": 220, "other_cd": 190},
                {"category": "V-A", "measured_diameter_nm": 220, "unit": "um"},
            ]
            start = [request(1, "initialize", protocolVersion="2025-06-18"),
                     request(None, "notifications/initialized")]
            judge = request(4, "tools/call", name="judge_vias", arguments={"rows": rows})
            init, tools, info, answer = exchange(root, start + [
                request(2, "tools/list"), request(3, "tools/call", name="describe_model"), judge])
            self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
            self.assertEqual([t["name"] for t in tools["result"]["tools"]],
                             ["describe_model", "judge_vias", "list_workbooks", "judge_workbook",
                              "report_discrepancy", "case_history", "compare_workbook"])
            result = answer["result"]
            self.assertFalse(result["isError"])
            data = json.loads(result["content"][0]["text"])
            self.assertEqual(data, result["structuredContent"])
            self.assertEqual(data["model_sha256"], info["result"]["structuredContent"]["model_sha256"])
            self.assertTrue(data["synthetic_only"])
            self.assertIn("dialogues/Q2.md", data["evidence"])
            self.assertEqual(data["results"][0]["via"], "試験1")
            self.assertEqual([row.get("reason", row["status"]) for row in data["results"]],
                             ["OK", "NG", "missing_measurement", "multiple_measurements",
                              "unknown_unit", "unsupported_field", "conflicting_unit"])
            (root / "evidence/dialogues/Q2.md").write_text("changed", encoding="utf-8")
            failed = exchange(root, start + [judge])[-1]["result"]
            self.assertTrue(failed["isError"])
            self.assertEqual(failed["structuredContent"], {"error": "model_or_evidence_invalid"})

    def test_bad_requests_leave_server_usable(self):
        bad = request(3, "tools/call", name="judge_vias", arguments={"rows": [{}]})
        init, duplicate, invalid, unknown, denied, ping = exchange(server.ROOT, [
            request(1, "initialize", protocolVersion="unknown"),
            bad.replace("[{}]", r'[{"category":"V-A","c\u0061tegory":"V-B"}]'),
            "not json", request(4, "apply"), request(5, "tools/call", name="adopt"),
            request(None, "tools/call", name="judge_vias"), request(6, "ping")])
        self.assertEqual(init["result"]["protocolVersion"], server.VERSIONS[0])
        self.assertEqual([r["error"]["code"] for r in (duplicate, invalid, unknown, denied)],
                         [-32700, -32700, -32601, -32602])
        self.assertEqual(ping["result"], {})

    def test_stale_version_bad_arguments_and_execution_failure_are_not_holds(self):
        with patch.object(server, "predict", side_effect=OSError("sensitive local path")) as predict:
            for args in ({}, {"rows": []}, {"rows": [{}] * 51}, {"rows": [1]},
                         {"rows": [{}], "path": "Candidate.lean"}):
                self.assertTrue(server.call("judge_vias", args)["isError"])
            stale = server.call("judge_vias", {"expected_model_sha256": "old", "rows": [{}]})
            self.assertEqual(stale["structuredContent"], {"error": "model_version_mismatch"})
            predict.assert_not_called()
            failed = server.call("judge_vias", {"rows": [{}]})
            self.assertTrue(failed["isError"])
            self.assertEqual(failed["structuredContent"], {"error": "lean_execution_failed"})
            self.assertNotIn("sensitive", str(failed))
