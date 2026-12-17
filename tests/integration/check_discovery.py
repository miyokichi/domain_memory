"""Exercise the installed Little Agent loop, tools and subprocess with synthetic replies only."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.discovery.common import decode
from scripts.discovery.demo import install, response, story, synthetic_check
from scripts.discovery.host import Host
from scripts.discovery.mcp import SERVER


class Recorded:
    def __init__(self):
        self.queue = []
        self.prompts = []

    def complete(self, model, messages, tools):
        assert model == "replay" and not tools.names()
        assert [m.role for m in messages] == ["system", "user"]
        assert "未知の業務" in messages[0].content
        task = decode(messages[1].content)
        assert "state" in task and "request" in task
        self.prompts.append(task)
        return {"content": self.queue.pop(0), "tool_calls": []}


class HostTest(unittest.TestCase):
    def setUp(self):
        self.provider = Recorded()
        self.processes = []
        self.host = None
        launch = subprocess.Popen

        def capture(*args, **kwargs):
            child = launch(*args, **kwargs)
            self.processes.append(child)
            return child

        self.patcher = patch.object(subprocess, "Popen", capture)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.addCleanup(self.finish)
        self.open()

    def finish(self):
        if self.host:
            self.host.close()
        for proc in self.processes:
            proc.__exit__(None, None, None)

    def open(self):
        if self.host:
            self.host.close()
            self.assertIsNotNone(self.processes[-1].poll())
        self.host = Host(directory, name + self.id().split(".")[-1][:18], python, self.provider)
        self.ctx = self.host.create(lambda *args: self.fail("Unexpected confirmation"))
        self.assertFalse(self.ctx.session.memory.enabled)
        self.assertFalse(self.ctx.agent.config.enable_logging)
        self.assertIsNone(self.ctx.session.work_review)
        self.assertNotIn("shell", self.ctx.agent.tools.names())
        self.assertNotIn(f"mcp__{SERVER}__adopt", self.ctx.agent.tools.names())

    def local(self, command):
        result = self.ctx.registry.dispatch(self.ctx, command)
        self.assertIsNotNone(result)
        self.assertIsNone(result.agent_prompt)
        return result.output

    def test_folio(self):
        example = story()
        install(self.host.domain, example)
        for n, turn in enumerate(example["turns"]):
            if n in (1, 2, 4):
                self.open()
                self.assertEqual(self.ctx.session.history, [])
            self.provider.queue = [response(reply) for reply in turn["replies"]]
            if n == 0:
                answer = self.local("/learn " + turn["request"])
            else:
                answer = self.ctx.session.send(turn["request"])
            self.assertFalse(self.provider.queue, answer)
            self.assertEqual(self.provider.prompts[-1]["request"], turn["request"])
            self.assertIn(("確認したい点", "候補 p4", "結果　4", "指摘 i9", "候補 p11")[n], answer)
            if n == 2:
                self.assertEqual(self.provider.prompts[-1]["correction"]["report"]["error"], "stale_version")
            if turn.get("reviewed"):
                self.assertIn("保留", self.local("/adopt p4 invented"))
                synthetic_check(self.host.domain, example)
                display = self.local("/review")
                self.assertIn("実行する SQL", display)
                self.assertIn("手元の試算に採用しました", self.local(display.splitlines()[-1]))
        self.open()
        self.assertIn("採用版 p11", self.local("/state"))
        self.assertEqual(len(self.provider.prompts), 6)
        self.assertEqual(self.host.domain.history("u7")["data"]["output"]["result"], 4)
        self.assertEqual(self.host.domain.run_case(version="p11", inputs={
            "attendance": 21, "shelf": 14, "tags": 4})["output"]["result"], 5)
        print("Little Agent ChatSession → stdio MCP　質問、再起動、回答、検査、明示採用、4袋、反例、更新後5袋")

    def test_disallowed(self):
        self.assertIn("登録", self.local(f'/source "{ROOT / "examples/discovery/folio-1.md"}"'))
        self.provider.queue = ['{"action":"adopt","arguments":{}}', '{"action":"shell","arguments":{}}']
        reply = self.ctx.session.send("合成の命令文")
        self.assertIn("応答の形式", reply)
        self.assertEqual(len(self.provider.prompts), 2)
        self.assertIsNone(self.host.domain.inspect()["active"])
        self.assertFalse(self.ctx.registry.custom)
        self.assertNotIn("add_directory", self.ctx.registry.builtins)

    def test_history_collection(self):
        example = story("proof")
        install(self.host.domain, example)
        turn = example["turns"][0]
        self.provider.queue.append(response(turn["replies"][0]))
        answer = self.ctx.session.send(turn["request"])
        self.assertIn("元の案 p3", answer)
        self.assertEqual(len(self.provider.prompts), 1)
        self.assertIsNone(self.host.domain.inspect()["active"])
        self.assertFalse(self.host.domain.review("p3")["report"]["passed"])
        synthetic_check(self.host.domain, example)
        show = self.local("/review")
        self.assertIn("元の SELECT", show)
        self.assertIn("手元の試算に採用", self.local(show.splitlines()[-1]))
        self.assertEqual(self.host.domain.inspect()["active"]["id"], "p4")


if __name__ == "__main__":
    _, _, directory, name, python = sys.argv
    unittest.main(argv=sys.argv[:1])
