"""Run with the host's Python. Only the LLM's choice of calls is scripted."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from little_agent import agents
from little_agent.config import AgentConfig
from little_agent.control import StopController
from little_agent.factory import build_agent
from little_agent.mcp.manager import McpManager
from little_agent.session import ChatSession


class ScriptedLLM:
    def __init__(self, filename=None, report=False):
        self.filename = filename
        self.report = report
        self.workbook = None

    def complete(self, model, messages, tools):
        if not tools.names():
            return {"content": '{"skills":[]}'}
        replies = []
        for message in messages:
            if message.role == "tool":
                _, sep, payload = message.content.partition("\nOK: ")
                if not sep:
                    raise AssertionError(message.content)
                replies.append(payload)
        if len(replies) >= 2 + self.report:
            return {"content": replies[-1], "tool_calls": []}
        name, args = "describe_model", {}
        if replies:
            name = "judge_vias"
            args = {"expected_model_sha256": json.loads(replies[0])["model_sha256"], "rows": [
                {"via": "試験1", "category": "V-A", "measured_diameter_nm": 209},
                {"via": "試験2", "category": "V-B", "measured_diameter_nm": 209},
                {"via": "試験3", "category": "V-A", "design_diameter_nm": 240},
            ]}
            if self.filename:
                name = "judge_workbook"
                args.pop("rows")
                args["filename"] = self.filename
            if len(replies) == 2:
                self.workbook = json.loads(replies[1])
                name = "report_discrepancy"
                args = {"case_id": self.workbook["results"][0]["case_id"], "note": "合成の照合依頼"}
        return {"content": "", "tool_calls": [
            {"id": f"call{len(replies)}", "name": f"mcp__domain_model__{name}", "arguments": args}
        ]}


class ChatTest(unittest.TestCase):
    def setUp(self):
        # Keep ownership of real child pipes until the host has closed its manager.
        # Some little_agent releases wait for exit but leave stdout/stderr to GC.
        launch = subprocess.Popen

        def own_process(*args, **kwargs):
            child = launch(*args, **kwargs)
            self.addCleanup(child.__exit__, None, None, None)
            return child

        scope = patch.object(subprocess, "Popen", own_process)
        scope.start()
        self.addCleanup(scope.stop)

    def chat(self, llm):
        config = AgentConfig(model="local", workspace=Path.cwd(), require_confirmation=True,
                             openai_api_key=None, openai_base_url="https://example.invalid",
                             enable_logging=False, mcp_config_paths=(config_file,))
        manager = McpManager.from_config(config)
        profile = agents.load_profile(Path(os.environ["LITTLE_AGENT_AGENTS_DIR"]), "inspection")
        confirmed = []

        def confirm(name, args):
            confirmed.append(name)
            return True

        agent = build_agent(config, profile, confirm, StopController(config.stop_hotkey),
                            mcp=manager.view(profile.mcp_selection()))
        try:
            names = ["mcp__domain_model__" + n for n in (
                "describe_model", "judge_vias", "list_workbooks", "judge_workbook",
                "report_discrepancy", "case_history", "compare_workbook")]
            self.assertCountEqual([n for n in agent.tools.names() if n.startswith("mcp__")], names)
            self.assertEqual(profile.max_tool_steps, 12)
            self.assertEqual(profile.core_tools, [])
            self.assertTrue(all(agent.tools.get(name).requires_confirmation for name in names))
            agent.llm = llm
            text = ChatSession(agent).send("合成票を判定してください。")
            self.assertEqual(confirmed[0], names[0])
            return json.loads(text)
        finally:
            manager.close()

    def test_chat_to_lean(self):
        data = self.chat(ScriptedLLM())
        self.assertTrue(data["synthetic_only"])
        rows = data["results"]
        self.assertEqual([r["via"] for r in rows], ["試験1", "試験2", "試験3"])
        self.assertEqual([r["status"] for r in rows], ["OK", "NG", "hold"])
        self.assertEqual([r["rule"] for r in rows[:2]], ["LAB-7 第1版 §2", "LAB-7 第1版 §3"])
        self.assertEqual(rows[2]["reason"], "missing_measurement")
        print("Little Agent ChatSession → MCP → Lean", data["id"], rows)

    def test_reopen(self):
        first = ScriptedLLM("inspection-A.xlsx", report=True)
        self.assertTrue(self.chat(first)["pending"])
        second = self.chat(ScriptedLLM(first.filename))
        self.assertEqual(second["sha256"], first.workbook["sha256"])
        self.assertEqual(second["results"][0]["reason"], "pending_review")
        for before, after in zip(first.workbook["results"][1:], second["results"][1:], strict=True):
            self.assertEqual(before["status"], after["status"])
        other = self.chat(ScriptedLLM("inspection-B.xlsx"))
        self.assertFalse(any(r.get("reason") == "pending_review" for r in other["results"]))
        print("Excel → report → restart → pending_review. Other rows unchanged.")


if __name__ == "__main__":
    config_file = Path(sys.argv.pop())
    unittest.main()
