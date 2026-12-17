from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.discovery.common import Problem
from scripts.discovery.demo import replay, story
from scripts.discovery.domain import Domain
from scripts.discovery.mcp import call
from scripts.discovery.present import summary
from scripts.discovery.tables import extract
from test_discovery_guardrails import confirmed


class TableTests(unittest.TestCase):
    def model(self, name):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        domain = Domain(Path(tmp.name) / "test.db")
        replay(domain, story(name))
        return domain

    def test_suggestions_require_confirmation_and_avoid_ambiguous_matches(self):
        dm = self.model("route")
        header = "受付番号,資料名,場所,状態,持参"
        rows = "\nA,原版,館外,公開,有\nB,複製,館内,非公開,無"
        src = dm.source("表.csv", header + rows)["id"]
        offered = call(dm, "run_table", dict(version="p2", source=src, suggest=True))["structuredContent"]
        self.assertEqual(offered.get("status"), "awaiting_mapping", offered)
        self.assertEqual(offered["binding"]["columns"]["publication"], "状態")
        self.assertNotIn("runs", offered)
        self.assertNotIn("token", offered)
        self.assertNotIn("last_run", dm.inspect())
        self.assertIn("確認", summary("run_table", offered))
        self.assertEqual(confirmed(dm, offered)["runs"][0]["output"]["result"], "巡回担当")
        added = dm.source("新しい表.csv", header + ",記録\nA,原版,館外,公開,有,非公開\nB,複製,館内,非公開,無,公開")
        head = dm.history()["head"]
        ambiguous = dm.run_table(version="p2", source=added["id"], suggest=True)
        self.assertEqual(ambiguous["status"], "needs_mapping")
        self.assertNotIn("publication", ambiguous["binding"]["columns"])
        self.assertNotIn("runs", ambiguous)
        self.assertEqual(head, dm.history()["head"])
        self.assertIn("区別", summary("run_table", ambiguous))
        with self.assertRaises(Problem):
            dm.run_table(version="p2", source=src, suggest=True, reuse="b1")

    def test_suggestion_never_guesses_a_key_or_reuses_automatically(self):
        dm = self.model("route")
        src = dm.source("表.csv", "元番号,先番号,資料名,場所,状態,持参\nA,X,原版,館外,公開,有\nB,Y,複製,館内,非公開,無")["id"]
        response = dm.run_table(version="p2", source=src, suggest=True)
        self.assertEqual(response["status"], "needs_mapping")
        self.assertNotIn("key", response["binding"])
        self.assertNotIn("last_run", dm.inspect())

    def test_previous_operator_choice_wins_over_a_new_guess_without_running(self):
        dm = self.model("folio")
        text = "番号,棚,実績,札,来場者\n01,6,3,1,10"
        first = dm.source("当日.csv", text)["id"]
        user = dict(version="p11", key="番号", columns={"shelf": "棚", "tags": "札", "attendance": "実績"})
        b = confirmed(dm, dm.run_table(source=first, **user))
        src = dm.source("翌日.csv", text)["id"]
        view = dm.run_table(version="p11", source=src, suggest=True)
        self.assertEqual(view["status"], "awaiting_mapping")
        self.assertEqual(view["binding"], dict(user, source=src))
        self.assertIn(b["id"], dm.review_mapping()["reasons"]["実績"])
        self.assertEqual(dm.inspect()["last_batch"]["id"], b["id"])

    def test_old_labels_and_codes_do_not_substitute_for_current_input(self):
        dm = self.model("route")
        for header in ("以前の状態", "参考情報", "previous status", "前回の公開区分"):
            text = f"番号,資料名,場所,{header},持参\nA,原版,館外,公開,有\nB,複製,館内,非公開,無"
            src = dm.source("新.csv", text)["id"]
            offer = dm.run_table(version="p2", source=src, suggest=True)
            self.assertEqual(offer["status"], "needs_mapping")
            self.assertNotIn("publication", offer["binding"]["columns"])

    def test_per_row_preserves_missing_and_reuse_is_strict(self):
        dm = self.model("folio")
        text = "ID,棚,申込,札,来場者\n01,6,10,1,3\n02,6,18,2,\n03,1,4,2,4"
        first = dm.source("案件.csv", text)["id"]
        args = dict(version="p11", key="ID", columns={"shelf": "棚", "tags": "札", "attendance": "来場者"})
        batch = confirmed(dm, dm.run_table(source=first, **args))
        self.assertEqual([r["output"]["result"] for r in batch["runs"]], [1, None, None])
        self.assertEqual(batch["runs"][1]["output"]["reason"], "missing_input")
        self.assertEqual(batch["runs"][2]["output"]["basis"], "r2")
        run = dm.history(batch["runs"][0]["id"])["data"]
        self.assertEqual(run["origins"][0]["lines"], [2])
        self.assertEqual(run["inputs"]["attendance"], 3)
        self.assertIn("保留", summary("run_table", batch))
        other = dm.source("別日.csv", text.replace("10,1,3", "10,1,2"))["id"]
        second = dm.run_table(source=other, reuse=batch["id"], version="p11")
        self.assertEqual(second["runs"][0]["output"]["result"], 0)
        new = dm.source("追加.csv", text.replace("申込", "登録"))["id"]
        with self.assertRaisesRegex(Problem, "changed_headers"):
            dm.run_table(source=new, reuse=batch["id"], version="p11")
        dm.withdraw(first, "無効な様式")
        with self.assertRaisesRegex(Problem, "obsolete_binding"):
            dm.run_table(source=other, reuse=batch["id"], version="p11")

    def test_grouped_rows_never_pool_or_drop(self):
        dm = self.model("market")
        source = dm.source("新形式.tsv", "日\t動作\t店\t箱\n木\t受取\tQ\t7\n金\t取消\tR\t1\n"
                           "木\t受取\tR\t8\n金\t受取\tQ\t5\n木\t受取\tR\t8")["id"]
        arg = dict(version="p2", source=source, key="日", columns={},
                   item_columns={"action": "動作", "store_code": "店", "box_count": "箱"})
        out = confirmed(dm, call(dm, "run_table", arg)["structuredContent"])
        self.assertEqual([r["rows"] for r in out["runs"]], [[2, 4, 6], [3, 5]])
        self.assertEqual([r["output"]["result"] for r in out["runs"]], [4, None])
        self.assertEqual(out["runs"][1]["output"]["basis"], "r2")

    def test_ambiguous_headers_no_partial_results(self):
        dm = self.model("route")
        for body in ("列,列\n原版,公開", "列,X\n原版,公開\n原版", "列,X\n原版,有\n複製,有"):
            src = dm.source("新表.csv", body)["id"]
            before = dm.history()["head"]
            with self.assertRaises(Problem):
                dm.run_table(source=src, version="p2", key="X", columns={"material_type": "列"})
            self.assertEqual(dm.history()["head"], before)
        self.assertNotIn("last_run", dm.inspect())

    def test_addressed_cells_and_non_first_header(self):
        dm = self.model("folio")
        model = dm.inspect()["active"]["model"]
        doc = {"title": "新帳票.xlsx", "text": 'シート 新\nA1="集計"\nA3="棚"\tB3="札"\tC3="出席者"\n'
                'A5=8\tB5=2\tC5=5\nA6=5\tC6=7'}
        arg = dict(version="p11", source="s1", header_row=3,
                   columns={"attendance": "出席者", "shelf": "棚", "tags": "札"})
        headers, cases = extract(model, doc, arg)
        self.assertEqual(headers, ["棚", "札", "出席者"])
        self.assertEqual(cases[0]["inputs"], {"shelf": 8, "tags": 2, "attendance": 5})
        self.assertIsNone(cases[1]["inputs"]["tags"])
        self.assertEqual(cases[1]["rows"], [6])

    def test_misread_shorter_category_is_held(self):
        dm = self.model("route")
        raw = "原版、館外、非公開、巡回票は有"
        source = dm.source("案件", raw, "user")["id"]
        fields = {"material_type": "原版", "destination": "館外", "publication": "非公開",
                  "circulation_slip": "有"}
        origins = [dict(field=k, quote=v) for k, v in fields.items()]
        case = dict(version="p2", source=source, inputs=fields, origins=origins)
        self.assertEqual(dm.run_case(**case)["output"]["result"], "権利係")
        fields["publication"] = "公開"
        self.assertEqual(dm.run_case(**case)["output"]["reason"], "unconfirmed_mapping")
        origins[2]["quote"] = "公開"
        self.assertEqual(dm.run_case(**case)["output"]["reason"], "unconfirmed_mapping")

    def test_conflicting_explicit_units_reject_binding(self):
        dm = self.model("folio")
        src = dm.source("別様式.csv", "実数（人）,総量［袋］,札（枚）\n3,6,1")["id"]
        with self.assertRaisesRegex(Problem, "confirm_header_unit"):
            dm.run_table(version="p11", source=src,
                         columns={"attendance": "実数（人）", "shelf": "総量［袋］", "tags": "札（枚）"})
