"""Exercise the installed Little Agent loop, tools and subprocess with synthetic replies only."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.discovery.common import decode, encode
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
        assert ("request" in task and ("state" in task or "sources" in task)) or "failures" in task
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

    def test_preview_is_read_only_and_matches_provider_first_request(self):
        from scripts.discovery.host import preview_request
        dm = self.host.domain
        dm.source("合成", "得点は本数の2倍")
        body = "この手順を覚えてください"
        before = dm.history()["head"]
        preview = self.local("/preview " + body)
        self.assertIn("example.invalid", preview)
        self.assertIn("得点は本数の2倍", preview)
        self.assertIn(body, preview)
        self.assertNotIn("openai_api_key", preview)
        request = decode(preview_request(dm, body)[1])
        self.assertEqual(before, dm.history()["head"])
        self.assertFalse(self.provider.prompts)
        self.provider.queue = ['{"action":"explain","arguments":{"message":"計画中"}}']
        self.ctx.session.send(body)
        self.assertEqual(self.provider.prompts, [request])

    def test_correct_failed_public_expectation_in_host(self):
        dm = self.host.domain
        note = "得点は本数の2倍"
        ref = dict(source=dm.source("合成", note)["id"], quote=note)
        args = dict(base="new", answers=[], reason="確認", model=dict(
            purpose="集計", inputs=[dict(name="n", type="integer", meaning="本数")], scope="合成",
            sql="SELECT n*2 AS result, 'r' AS basis FROM job",
            rules=[dict(id="r", claim=note, citations=[ref])]), tests=[
            dict(id="one", input={"n": 1}, expect=dict(basis="r", result="2")),
            dict(id="two", input={"n": 2}, expect=dict(basis="r", result=4))])
        version = dm.propose_model(**args)["id"]
        self.assertIn("検査失敗", self.local("/review"))
        amended = self.local("/amend " + encode(
            dict(version=version, test="one", expected=2, reason="数字の表記を訂正", **ref)))
        self.assertIn("自己検査を通過", amended)
        self.assertIn("数字の表記を訂正", self.local("/review"))
        self.assertFalse(self.ctx.session.can_adopt)
        self.assertFalse(self.provider.prompts)
        self.assertIsNone(self.host.domain.inspect()["active"])

    def test_header_only_does_not_send_a_case_key_even_on_retry(self):
        from scripts.discovery.common import encode
        from scripts.discovery.demo import replay
        domain = self.host.domain
        replay(domain, story("folio"))
        domain.source("無関係", "他資料の内容", "user")
        key = domain.source("秘密の表.csv", "番号,当日,棚,札\nprivate-01,21,14,4\nprivate-01,7,8,1")["id"]
        args = dict(version="p11", source=key, key="番号",
                    columns={"attendance": "当日", "tags": "札", "shelf": "棚"})
        self.provider.queue = [encode({"action": "run_table", "arguments": args})] * 2
        preview = self.local("/preview /match " + key)
        self.assertIn("当日", preview)
        self.assertNotIn("private-01", preview)
        self.assertFalse(self.provider.prompts)
        self.assertIn("duplicate_table_key", self.local("/match " + key))
        for data in self.provider.prompts:
            self.assertEqual(data["state"]["table"]["headers"], ["番号", "当日", "棚", "札"])
            for secret in ("private-01", "他資料の内容", "秘密の表"):
                self.assertNotIn(secret, encode(data))
        self.assertEqual(len(self.provider.prompts), 2)
        self.provider.queue = [encode({"action": "run_table", "arguments": dict(args, source="s1")}),
                               encode({"action": "run_case", "arguments": {}})]
        before = domain.history()["head"]
        self.assertIn("応答の形式", self.local("/match " + key))
        self.assertEqual(domain.history()["head"], before)
        self.assertIn("保留", self.local("/match s1 bad"))

    def test_switch_creates_an_isolated_session_and_keeps_old_business(self):
        first = self.host.name
        old_session = self.ctx.session
        old_session.domain.source("資料", "前の業務だけにある合成の文字列")
        self.assertIn("保留", self.local("/switch ../escape"))
        self.assertIs(self.ctx.session, old_session)
        self.assertIn("切り替え", self.local("/switch 合成の別業務"))
        self.assertIsNot(self.ctx.session, old_session)
        self.assertIsNone(self.ctx.session.last_review)
        self.assertIsNone(self.ctx.session.last_mapping)
        self.assertIsNotNone(self.processes[-2].poll())
        self.assertIn(first, self.local("/projects"))
        self.assertFalse(self.provider.prompts)
        self.provider.queue = ['{"action":"explain","arguments":{"message":"準備中"}}']
        self.ctx.session.send("新しい業務で質問")
        self.assertNotIn("前の業務だけ", str(self.provider.prompts[-1]))
        self.assertIn("前の業務だけ", self.local("/switch " + first))
        self.assertNotIn("新しい業務で質問", self.local("/state"))
        self.assertFalse(self.ctx.session.history)

    def test_explicit_match_allows_previously_archived_table(self):
        from scripts.discovery.demo import replay
        dm = self.host.domain
        replay(dm, story("folio"))
        rows = []
        for n in range(2):
            key = dm.source(f"{n}.csv", f"ID,attendance,shelf,tags\nsecret-{n},4,2,0")["id"]
            preview = self.local("/suggest " + key)
            rows.append(key)
            self.assertIn("表の試算", self.local(preview.splitlines()[-1]))
        self.assertNotIn(rows[0], {s["id"] for s in dm.inspect(for_learner=True)["sources"]})
        self.provider.queue = [encode({"action": "explain", "arguments": {"message": "確認中"}})]
        self.assertIn("確認中", self.local("/match " + rows[0]))
        self.assertNotIn("secret-", encode(self.provider.prompts))
        dm.withdraw(rows[0], "失効")
        self.assertNotIn("確認中", self.local("/match " + rows[0]))
        self.assertEqual(len(self.provider.prompts), 1)

    def test_offline_does_not_consult_provider_config_or_send(self):
        self.host.close()
        self.host = Host(directory, "オフライン", python, offline=True)
        with patch("scripts.discovery.host.AgentConfig.from_env", side_effect=AssertionError("Read config")):
            self.ctx = self.host.create(lambda *_: False)
            self.assertIn("送信・保存しません", self.ctx.session.send("送らない"))
            self.assertIn("オフライン", self.local("/learn"))
            self.assertFalse(self.host.domain.inspect()["sources"])
            self.assertIn("切り替え", self.local("/switch 合成2"))
            self.assertIn("送信・保存しません", self.ctx.session.send("切り替え後も送らない"))
            self.assertFalse(self.host.domain.inspect()["sources"])
            from scripts.discovery.demo import replay
            replay(self.host.domain, story("folio"))
            src = self.host.domain.source("明日.csv", "ID,attendance,shelf,tags\nA,4,2,0")["id"]
            result = self.local("/suggest " + src)
            self.assertIn("試算前", result)
            self.assertIn("仮の対応", result)
            self.assertIn("/confirm", result.splitlines()[-1])
            self.assertNotIn("last_batch", self.host.domain.inspect())
            self.assertIn("表の試算", self.local(result.splitlines()[-1]))
            row = self.host.domain.recent_runs()[0]
            self.assertIn("手元に記録", self.local(f"/flag {row['id']} unknown 票と控えが一致しません"))
            issue = self.host.domain.inspect()["issues"][0]
            self.assertEqual(issue["case_id"], "A")
            self.assertEqual(issue["run"], row["id"])
            self.assertFalse(self.provider.prompts)

    def test_cannot_change_a_malformed_question_to_an_unsupported_rule(self):
        self.provider.queue = ['{"action":"ask_user","arguments":{"observations":[]}}',
                               response(story()["turns"][1]["replies"][0])]
        result = self.ctx.session.send("何を使うか分からない")
        self.assertIn("形式", result)
        self.assertEqual(len(self.provider.prompts), 2)
        self.assertNotIn("pending", self.host.domain.inspect())

    def test_guided_setup_keeps_formula_private_from_case_writer_and_uses_mcp(self):
        dm = self.host.domain
        dm.source("合成", "配点は1本あたり2点。係数の訂正は責任者に確認してください。")
        plan = dict(purpose="旗の得点", result="integer", table="job",
                    fields=[dict(label="本数", type="integer", min=0)])
        formula = dict(expression="col1 * 3", scope="旗", claim="回答で1本3点に更新")
        cases = dict(examples=[dict(input=dict(col1=n), calculation=f"{n}本を3倍", result=n*3) for n in (2, 4, 5)])
        self.provider.queue = [encode(plan)]
        self.assertIn("業務の項目案", self.local("/outline 旗の得点を求めたい"))
        self.assertIn("/note", self.local("/compose"))
        self.assertEqual(len(self.provider.prompts), 1)
        self.assertIn("まだ送信していません", self.local("/note 最新の配点は1本3点です。"))
        self.assertIn("資料または質問が変わりました", self.local("/compose"))
        self.provider.queue = [encode(plan), encode(formula), encode(cases)]
        self.assertIn("業務の項目案", self.local("/outline"))
        self.assertIn("最大2回", self.local("/preview /compose"))
        self.assertIn("自己検査を通過", self.local("/compose"))
        self.assertEqual(len(self.provider.prompts), 4)
        self.assertFalse(self.provider.queue)
        self.assertEqual(self.provider.prompts[-1], self.provider.prompts[-2])
        self.assertNotIn("col1 * 3", encode(self.provider.prompts[-1]))
        self.assertEqual(len(dm.review()["arguments"]["model"]["rules"][0]["citations"]), 2)
        self.assertIsNone(dm.inspect()["active"])
        self.assertFalse(dm.review()["independent"]["ready"])
        self.local("/review")
        result = self.local('/test {"input":{"col1":7},"expected":21}')
        self.assertIn("手元の試算に採用しました", self.local(result.splitlines()[-1]))
        self.assertIn("初版専用", self.local("/outline"))

    def test_guided_missing_definition_goes_back_to_the_operator(self):
        dm = self.host.domain
        dm.source("合成", "点数は確定した本数から計算する。")
        plan = encode(dict(purpose="点数", result="integer", table="job",
                           fields=[dict(label="本数", type="integer")]))
        self.provider.queue = [encode({"question": "1本の配点はいくつですか"})]
        self.assertIn("確認したい点", self.local("/compose " + plan))
        self.assertIsNone(dm.inspect().get("pending"))
        self.assertIn("/note", self.local("/compose " + plan))
        self.assertEqual(len(self.provider.prompts), 1)
        self.local("/note 1本あたり3点です")
        self.provider.queue = [encode(dict(expression="col1 * 3", scope="全員", claim="3倍")),
                               encode(dict(examples=[dict(input={"col1": i}, result=3*i) for i in (1, 2, 3)]))]
        self.assertIn("自己検査を通過", self.local("/compose " + plan))
        self.assertEqual(dm.review()["arguments"]["answers"][0]["question"], "q2")
        self.assertEqual(len(self.provider.prompts), 3)

    def test_correct_formula_keeps_expected_values_and_uses_only_cited_feedback(self):
        dm = self.host.domain
        dm.source("合成", "個数の3倍。最後に1点を加える。")
        plan = encode(dict(purpose="総得点", result="integer", table="job", fields=[dict(label="個数", type="integer")]))
        self.provider.queue = [encode(dict(expression="col1*3", claim="3倍の後1点を加算", scope="全体")),
                               encode({"examples": [dict(input={"col1": i}, result=i*3+1) for i in (1, 2)]})]
        self.assertIn("検査に失敗", self.local("/compose " + plan))
        initial = dm.review()
        self.assertIn("/repair p2", self.local("/review"))
        self.assertIn("引用", self.local("/repair p2 最後に2点を加える"))
        query = "/repair p2 最後に1点を加える。"
        self.assertIn("失敗", self.local("/preview " + query))
        self.assertEqual(len(self.provider.prompts), 2)
        self.provider.queue = [encode({"sql": "SELECT col1*3+1 AS result, 'r' AS basis FROM job"})]
        self.assertIn("自己検査を通過", self.local(query))
        self.assertEqual(len(self.provider.prompts), 3)
        fixed = dm.review()
        self.assertEqual(fixed["arguments"]["tests"], initial["arguments"]["tests"])
        self.assertNotEqual(fixed["version"], initial["version"])
        self.assertNotIn("independent", self.provider.prompts[-1])
        self.assertFalse(dm.inspect()["active"])
        self.assertIn("状況が変わりました", self.local(query))
        self.assertEqual(len(self.provider.prompts), 3)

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
