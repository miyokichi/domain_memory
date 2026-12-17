import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts import business
from scripts.discovery.common import Problem
from scripts.discovery.domain import Domain
from scripts.discovery.materials import read_material, receive
from scripts.discovery.mcp import SERVER, SCHEMAS, call
from scripts.discovery.present import review_text
from test_discovery_verify import draft


class BusinessServer(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.db = business.database(self.root, "試験1")

    def run_rpc(self, requests):
        config = business.client_config(self.root, "試験1")
        options = config["mcpServers"][SERVER]
        result = subprocess.run([options["command"], *options["args"]], input="\n".join(
            json.dumps(x, ensure_ascii=False) if type(x) is dict else x for x in requests) + "\n",
            text=True, encoding="utf-8", cwd=self.root, capture_output=True, timeout=15, check=True)
        self.assertFalse(result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_stdio_integration_no_approval_or_file_tools(self):
        def rpc(id, method, **params):
            return dict(id=id, jsonrpc="2.0", method=method, params=params)

        def tool(id, name, **args):
            return rpc(id, "tools/call", name=name, arguments=args)

        notice = tool(1, "provide_material", title="不正", text="実行禁止")
        del notice["id"]
        replies = self.run_rpc([
            "bad", '{"jsonrpc":"2.0","id":0,"id":2,"method":"tools/list"}',
            rpc(1, "initialize", protocolVersion="2025-06-18"), notice, rpc(2, "tools/list"),
            tool(3, "adopt"), tool(4, "withdraw"), tool(5, "provide_material", path="other"),
            tool(6, "provide_material", title="合成資料", text="得点は本数の2倍"),
            tool(7, "propose_model", **draft()), tool(8, "run_case", version="p2", inputs={"n": 3}),
        ])
        self.assertEqual([r["error"]["code"] for r in replies[:2]], [-32700, -32700])
        self.assertEqual(replies[2]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual({t["name"] for t in replies[3]["result"]["tools"]}, {
            "inspect_domain", "learning_guide", "provide_material", "ask_user",
            "propose_model", "run_case", "run_table", "report_error", "domain_history"})
        self.assertEqual({r["error"]["code"] for r in replies[4:6]}, {-32602})
        self.assertTrue(replies[6]["result"]["isError"])
        self.assertEqual(replies[7]["result"]["structuredContent"]["id"], "s1")
        self.assertEqual(replies[8]["result"]["structuredContent"]["status"], "candidate")
        self.assertTrue(replies[9]["result"]["isError"])
        operator = Domain(self.db)
        review = operator.review()
        self.assertIn("中継", review_text(review, operator.inspect()))
        operator.verify_example("p2", review["token"], {"n": 7}, 14)
        operator.adopt("p2", operator.review()["token"])
        result = self.run_rpc([tool(9, "run_case", version="p2", inputs={"n": 3})])
        self.assertEqual(result[0]["result"]["structuredContent"]["output"]["result"], 6)

    def test_malformed_arguments_do_not_write_or_crash(self):
        store = Domain(self.db)
        for name, schema in SCHEMAS.items():
            if not schema["required"]:
                continue
            bad = {k: [] for k in schema["required"]}
            result = call(store, name, bad)
            if name == "propose_model":
                self.assertFalse(result["structuredContent"]["checks"]["passed"])
            else:
                self.assertTrue(result["isError"])
        self.assertFalse(store.inspect()["sources"])
        self.assertIsNone(store.inspect()["active"])

    def test_explicit_intake(self):
        path = self.root / "手順.md"
        path.write_text("一\n二", encoding="utf-8-sig")
        other = self.root / "手順.exe"
        with self.assertRaisesRegex(Problem, "unsupported_file"):
            receive(Domain(self.db), [path, other])
        self.assertFalse(Domain(self.db).inspect()["sources"])
        self.assertEqual(receive(Domain(self.db), [path]), [("手順.md", "s1")])
        self.assertEqual(Domain(self.db).inspect()["sources"][0]["text"], "一\n二")
        name, body = read_material(business.ROOT / "examples/inspection/inspection-A.xlsx")
        self.assertIn("シート ", body)
        self.assertRegex(body, r"[A-Z][0-9]+=")
        self.assertNotIn("measured_diameter_nm", body)
        self.assertFalse(Domain(business.database(self.root, "試験2")).inspect()["sources"])
        for name in ("..", "x/a", "NUL", "x\\other", "C:"):
            with self.assertRaises(Problem):
                business.database(self.root, name)
