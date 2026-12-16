"""Run with the host's Python. Only the LLM's choice of calls is scripted."""
import json
from pathlib import Path
import sys
import unittest

from little_agent import agents
from little_agent.config import AgentConfig
from little_agent.control import StopController
from little_agent.factory import build_agent
from little_agent.mcp.manager import McpManager
from little_agent.session import ChatSession


class ScriptedLLM:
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
        if len(replies) >= 2:
            return {"content": replies[-1], "tool_calls": []}
        name, args = "describe_model", {}
        if replies:
            name = "judge_vias"
            args = {"expected_model_sha256": json.loads(replies[0])["model_sha256"], "rows": [
                {"via": "試験1", "category": "V-A", "measured_diameter_nm": 209},
                {"via": "試験2", "category": "V-B", "measured_diameter_nm": 209},
                {"via": "試験3", "category": "V-A", "design_diameter_nm": 240},
            ]}
        return {"content": "", "tool_calls": [
            {"id": f"call{len(replies)}", "name": f"mcp__domain_model__{name}", "arguments": args}
        ]}


class ChatTest(unittest.TestCase):
    def test_chat_to_lean(self):
        config = AgentConfig(model="local", workspace=Path.cwd(), require_confirmation=True,
                             openai_api_key=None, openai_base_url="https://example.invalid",
                             enable_logging=False, mcp_config_paths=(config_file,))
        manager = McpManager.from_config(config)
        self.addCleanup(manager.close)
        profile = agents.default_profile(config)
        confirmed = []

        def confirm(name, args):
            confirmed.append(name)
            return True

        agent = build_agent(config, profile, confirm, StopController(config.stop_hotkey),
                            mcp=manager.view(profile.mcp_selection()))
        names = ["mcp__domain_model__describe_model", "mcp__domain_model__judge_vias"]
        self.assertCountEqual([n for n in agent.tools.names() if n.startswith("mcp__")], names)
        self.assertTrue(all(agent.tools.get(name).requires_confirmation for name in names))
        agent.llm = ScriptedLLM()
        text = ChatSession(agent).send("合成票の3行を判定してください。")
        # The host can share a single confirmation across calls within one turn.
        self.assertIn(confirmed, [names[:1], names])
        data = json.loads(text)
        self.assertTrue(data["synthetic_only"])
        rows = data["results"]
        self.assertEqual([r["via"] for r in rows], ["試験1", "試験2", "試験3"])
        self.assertEqual([r["status"] for r in rows], ["OK", "NG", "hold"])
        self.assertEqual([r["rule"] for r in rows[:2]], ["LAB-7 第1版 §2", "LAB-7 第1版 §3"])
        self.assertEqual(rows[2]["reason"], "missing_measurement")
        print("Little Agent ChatSession → MCP → Lean", data["id"], rows)


if __name__ == "__main__":
    config_file = Path(sys.argv.pop())
    unittest.main()
