"""Synthetic little_agent snapshots, human confirmation and stdio boundaries."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from src.domain_memory.demo import HEADER, query, review, run
from src.domain_memory.learn import learn_header
from src.domain_memory.memory import Memory
from src.domain_memory.server import read


ROOT = Path(__file__).resolve().parents[1]
RID = "a" * 32
FID = RID + ":1"
LOCATION = "評価!G8"


def snapshot():
    record = review(4, "new.xlsx", "L2", LOCATION, "実測欄だけ使用", "correction")
    record.update(review_id=RID, session_id="work", new_from=3)
    record["log"] = [
        dict(id="work:1", sequence=1, role="tool", succeeded=True, tool="read_file",
             arguments={"path": "new.xlsx"}, text="L2 評価!G8 測定結果 / CD"),
        dict(id="work:2", sequence=2, role="assistant", text="G8を使用しますか？"),
        dict(id="work:3", sequence=3, role="user", text="はい。実測欄だけ使用してください。"),
    ]
    for event in record["log"]:
        event["workspace"] = "synthetic"
    finding = record["findings"][0]
    finding.update(id=FID, evidence=[dict(log_id="work:2", quote="G8を使用しますか？"),
                                    dict(log_id="work:3", quote="実測欄だけ使用")])
    finding["documents"][0]["log_ids"] = ["work:1"]
    record["findings"].append(dict(finding, id=RID + ":2", status="hold", kind="question"))
    return record


class LearningWorkflow(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "domain.sqlite3"
        self.memory = Memory(self.path)
        self.addCleanup(self.memory.close)
        run(self.memory)
        self.corrected = query(layout="L2", day="2026-05-31")
        for cell in self.corrected["cells"]:
            cell["source"] = "new.xlsx"
        self.cases = read(ROOT / "examples" / "3_suite.json")
        row = next(t for t in self.cases if t["name"] == "layout")
        row.update(expect={"result": "OK", "rule.revision": "A", "cell.location": LOCATION},
                   expect_change=dict(kind="resolved_mapping", finding_id=FID, reason="L2実測欄を確認"))

    def cli(self, *args):
        output = subprocess.check_output([sys.executable, str(ROOT / "server.py"),
                                          "--db", str(self.path), *args], encoding="utf-8", timeout=10)
        return json.loads(output)

    def mcp(self, *calls):
        requests = [dict(jsonrpc="2.0", id=0, method="initialize"),
                    dict(jsonrpc="2.0", method="notifications/initialized")]
        for number, (name, args) in enumerate(calls, 1):
            requests.append(dict(jsonrpc="2.0", id=number, method="tools/call",
                                 params=dict(name=name, arguments=args)))
        output = subprocess.check_output(
            [sys.executable, str(ROOT / "server.py"), "--db", str(self.path), "serve"],
            input="".join(json.dumps(r) + "\n" for r in requests), encoding="utf-8", timeout=10)
        results = [json.loads(line)["result"] for line in output.splitlines()[1:]]
        self.assertEqual(len(results), len(calls))
        return results

    def payload(self, result):
        self.assertFalse(result["isError"], result)
        return json.loads(result["content"][0]["text"])

    def test_t11_t12_work_review_through_stdio_and_restart(self):
        source = self.path.with_name("work-review.sqlite3")
        with closing(sqlite3.connect(source)) as db, db:
            db.execute("""CREATE TABLE reviews (
                id TEXT PRIMARY KEY, snapshot TEXT NOT NULL, state TEXT NOT NULL,
                lease_until REAL NOT NULL DEFAULT 0, receipt TEXT, error TEXT)""")
            db.execute("INSERT INTO reviews(id,snapshot,state) VALUES (?,?,?)",
                       (RID, json.dumps(snapshot()), "processed"))
        original = source.read_bytes()
        for _ in range(2):
            self.assertEqual(self.cli("import-db", str(source), RID),
                             dict(ready=[FID], held=[RID + ":2"]))
        self.assertEqual(self.memory.db.execute("SELECT count(*) FROM evidence WHERE id=?",
                                                (FID,)).fetchone()[0], 1)
        context = {k: v for k, v in self.corrected.items() if k != "cells"}
        args = dict(finding_id=FID, corrected=self.corrected)
        results = self.mcp(("context", context), ("diagnose", self.corrected),
                           ("suggest_header", args), ("check", self.corrected),
                           ("contrast", read(ROOT / "examples" / "contrast.json")))
        ctx, diagnostic, proposal, held, contrast = map(self.payload, results)
        self.assertEqual(ctx["bindings"], [])
        self.assertEqual(diagnostic["candidate_headers"], [HEADER])
        self.assertEqual(diagnostic["next_action"], "inspect_source")
        self.assertEqual(held["result"], "UNKNOWN")
        self.assertEqual(held["decision_id"], 4)
        self.assertEqual(len(contrast["hypotheses"]), 4)
        draft = str(proposal["draft"])
        path = self.path.with_suffix(".json")
        path.write_text(json.dumps(self.cases), encoding="utf-8")
        view = self.cli("review-binding", draft)
        attempts = self.mcp(("confirm_binding", view), ("confirm-binding", view), ("approve", view),
                            ("suggest_header", dict(args, confirmed_binding=view["candidate"])))
        self.assertTrue(all(r["isError"] for r in attempts))
        self.assertIn("unconfirmed_binding", self.cli("evaluate", draft, str(path))["errors"])
        self.cli("confirm-binding", draft, "verifier", "--accept-candidate", view["candidate_hash"])
        report = self.cli("evaluate", draft, str(path))
        self.assertTrue(report["passed"])
        self.assertEqual(self.payload(self.mcp(("diagnose", self.corrected))[0]), diagnostic)
        self.cli("approve", draft, str(path), "publisher", "--accept-diff", report["diff_hash"])
        later = query("199", day="2026-05-31", layout="L2", location="評価!K11")
        for cell in later["cells"]:
            cell["source"] = "next.xlsx"
        answer, new = map(self.payload, self.mcp(("check", self.corrected), ("diagnose", later)))
        self.assertEqual((answer["version"], answer["result"]), (4, "OK"))
        self.assertEqual((new["result"], new["margin_nm"]), ("NG", "-1"))
        self.assertEqual(new["cell"], later["cells"][1])
        self.assertEqual(new["binding"]["source"], "new.xlsx")
        self.assertEqual(new["binding"]["location"], LOCATION)
        self.assertEqual(new["binding"]["finding_id"], FID)
        self.assertNotIn("question_if_unresolved", new)
        with closing(Memory(self.path)) as reopened:
            self.assertEqual(reopened.version()[0], 4)
            rows = reopened.db.execute("SELECT response FROM decisions ORDER BY id").fetchall()
            self.assertEqual(len(rows), 5)
            self.assertEqual(json.loads(rows[3][0])["result"], "UNKNOWN")
            self.assertEqual(json.loads(rows[4][0])["result"], "OK")
            self.assertEqual(reopened.diagnose(self.corrected, version=3), diagnostic)
            published = reopened.db.execute("SELECT report FROM drafts WHERE id=?", (draft,)).fetchone()
            self.assertEqual(json.loads(published[0])["confirmation"]["reviewer"], "verifier")
            for key, value in (("product", "P2"), ("stage", "dep"), ("item", "width"),
                               ("line", "OLD"), ("layout", "L3")):
                self.assertEqual(reopened.diagnose(dict(later, **{key: value}))["result"], "UNKNOWN")
        self.assertEqual(source.read_bytes(), original)

    def test_diagnosis_read_only_and_reproducible(self):
        before = self.path.read_bytes()
        with self.memory.db:
            self.memory.db.execute("PRAGMA query_only=ON")
            trace = self.memory.diagnose(self.corrected)
        self.assertEqual(trace["candidates"][1]["reason"], "unmapped_header")
        self.assertEqual(trace["candidate_headers"], [HEADER])
        self.assertEqual(trace["rule"]["revision"], "A")
        self.assertIn("L2", trace["question_if_unresolved"])
        self.assertEqual(trace["scope"]["layout"], "L2")
        self.assertEqual(trace["candidates"][1]["cell"], self.corrected["cells"][1])
        path = self.path.with_suffix(".json")
        path.write_text(json.dumps(self.corrected), encoding="utf-8")
        self.assertEqual(self.cli("diagnose", str(path), "--version", "3"), trace)
        self.assertEqual(before, self.path.read_bytes())

    def test_import_never_initializes_the_source_as_the_domain_database(self):
        source = self.path.with_name("source.sqlite3")
        with closing(sqlite3.connect(source)) as db:
            db.execute("CREATE TABLE reviews(id TEXT PRIMARY KEY, snapshot TEXT, state TEXT)")
        original = source.read_bytes()
        response = subprocess.run([sys.executable, str(ROOT / "server.py"), "--db", str(source),
                                   "import-db", str(source), RID], capture_output=True, timeout=10)
        self.assertNotEqual(response.returncode, 0)
        self.assertEqual(original, source.read_bytes())

    def test_t08_same_address_requires_unique_document_and_revision(self):
        self.memory.import_review(snapshot())
        q = self.corrected
        q["cells"].append(dict(q["cells"][1], source="other.xlsx"))
        with self.assertRaises(ValueError):
            learn_header(self.memory, FID, q, LOCATION)
        edit = learn_header(self.memory, FID, q, LOCATION, source="new.xlsx", revision="L2")
        self.assertEqual(edit["source"], "new.xlsx")
        for source, revision in (("other.xlsx", "L2"), ("new.xlsx", "L3")):
            with self.assertRaises(ValueError):
                learn_header(self.memory, FID, q, LOCATION, source=source, revision=revision)
        q["cells"].append(dict(q["cells"][1]))
        with self.assertRaises(ValueError):
            learn_header(self.memory, FID, q, LOCATION, source="new.xlsx", revision="L2")

    def test_suggest_from_logged_query_and_report_existing_conflict(self):
        record = snapshot()
        record["log"][0].update(tool="mcp__domain__check", arguments=self.corrected,
                                text="UNKNOWN")
        self.memory.import_review(record)
        proposal = self.cli("suggest", FID)
        candidate = self.memory.review_binding(proposal["draft"])
        self.assertEqual(candidate["candidate"]["layout"], "L2")
        self.assertEqual(candidate["candidate"]["header"], HEADER)
        self.assertIsNone(candidate["confirmation"])
        self.assertEqual(self.memory.diagnose(self.corrected)["result"], "UNKNOWN")
        other = dict(candidate["candidate"], kind="binding", layout="L1", finding_id=FID)
        conflict = self.memory.propose(other)
        self.assertEqual(conflict["reason"], "binding_conflict")
        self.assertEqual(conflict["existing"]["source"], "lot-A.xlsx")
        self.assertEqual(conflict["candidate"]["source"], "new.xlsx")

    def test_t06_no_inference_from_free_text_or_overlapping_document_ids(self):
        record = snapshot()
        record["log"][0].update(text="L20 評価!G80 測定結果 / CD")
        self.memory.import_review(record)
        with self.assertRaises(ValueError):
            learn_header(self.memory, FID)
        with self.assertRaises(ValueError):
            edit = learn_header(self.memory, FID, self.corrected)
            draft = self.memory.propose(edit)["draft"]
            view = self.memory.review_binding(draft)
            self.memory.confirm_binding(draft, "qa", view["candidate_hash"])

    def test_structured_design_observation_cannot_be_relabelled_by_supplying_new_input(self):
        record = snapshot()
        original = query(layout="L2")
        original["cells"][1].update(source="new.xlsx", role="design")
        record["log"][0].update(arguments=original, text="OK")
        self.memory.import_review(record)
        with self.assertRaises(ValueError):
            learn_header(self.memory, FID)
        with self.assertRaises(ValueError):
            edit = learn_header(self.memory, FID, self.corrected)
            draft = self.memory.propose(edit)["draft"]
            view = self.memory.review_binding(draft)
            self.memory.confirm_binding(draft, "qa", view["candidate_hash"])

    def test_new_header_is_only_a_hint_and_malformed_input_is_explained(self):
        unknown = query(header="結果 / 新しい径", layout="L3")
        trace = self.memory.diagnose(unknown)
        self.assertEqual(trace["result"], "UNKNOWN")
        self.assertEqual(trace["next_action"], "inspect_source")
        self.assertEqual(trace["candidate_headers"], ["結果 / 新しい径"])
        self.assertNotIn("binding", trace)
        missing = query()
        del missing["cells"][1]["location"]
        trace = self.memory.diagnose(missing)
        self.assertIn("location", trace["missing"])
        self.assertEqual(trace["candidates"][1]["reason"], "invalid_input")
        trace = self.memory.diagnose(self.corrected)
        self.assertEqual(trace["hints"][0]["finding_id"], "demo2:1")

    def test_t05_design_and_bare_cd_refused_in_both_proposal_paths(self):
        self.memory.import_review(snapshot())
        edit = learn_header(self.memory, FID, self.corrected, LOCATION)
        for header in ("CD", "設計 / CD", "目標 / CD", " 設計値 / CD "):
            with self.subTest(header=header):
                self.corrected["cells"][1]["header"] = header
                with self.assertRaises(ValueError):
                    learn_header(self.memory, FID, self.corrected, LOCATION)
                with self.assertRaises(ValueError):
                    self.memory.propose(dict(edit, header=header))

    def test_t04_t05_parent_order_missing_and_ambiguous(self):
        q = query("199", day="2026-05-31", location="評価!N11")
        q["cells"].reverse()
        q["cells"][1]["value"] = "500"
        answer = self.memory.diagnose(q)
        self.assertEqual((answer["result"], answer["cell"]["location"]), ("NG", "評価!N11"))
        self.assertEqual([c["reason"] for c in answer["candidates"]], ["selected", "design"])
        self.assertEqual(answer["version"], 3)
        self.assertEqual(answer["binding"]["finding_id"], "demo2:1")
        self.assertEqual(answer["rule"]["finding_id"], "demo1:1")
        self.assertNotIn("question_if_unresolved", answer)
        self.assertNotIn("next_action", answer)
        ambiguous = query()
        ambiguous["cells"].append(dict(ambiguous["cells"][1], location="評価!M12"))
        for case, cause in ((ambiguous, "ambiguous_input"), (query(header="CD"), "missing_parent"),
                            (query(None), "missing_input"), (query(unit="mm"), "invalid_input"),
                            (query(line=""), "missing_scope"), (query(line="OLD"), "no_rule")):
            with self.subTest(cause=cause):
                answer = self.memory.diagnose(case)
                self.assertEqual(answer["result"], "UNKNOWN")
                self.assertEqual(answer["diagnosis"], cause)
                self.assertTrue(answer["missing"])
                self.assertTrue(answer["question_if_unresolved"])
                self.assertTrue(answer["next_action"])

    def test_confirmation_is_bound_to_draft_and_verified_source(self):
        self.memory.import_review(snapshot())
        edit = learn_header(self.memory, FID, self.corrected)
        first, second = [self.memory.propose(edit)["draft"] for _ in range(2)]
        view = self.memory.review_binding(first)
        self.assertEqual(view["candidate"]["header"], HEADER)
        self.assertIsNone(view["confirmation"])
        for draft, actor in ((second, "qa"), (first, " ")):
            with self.assertRaises(ValueError):
                self.memory.confirm_binding(draft, actor, view["candidate_hash"])
        self.memory.confirm_binding(first, "qa", view["candidate_hash"])
        with self.assertRaises(ValueError):
            self.memory.confirm_binding(first, "another", view["candidate_hash"])
        self.assertFalse(self.memory.evaluate(second, self.cases)["passed"])
        self.assertEqual(self.memory.version()[0], 3)
        self.memory.reject(first, "withdrawn")
        with self.assertRaises(ValueError):
            self.memory.confirm_binding(first, "qa", view["candidate_hash"])

    def test_unlinked_document_cannot_be_confirmed(self):
        for i, change in enumerate(({"succeeded": False}, {"arguments": {"path": "wrong.xlsx"}})):
            record = snapshot()
            record["log"][0].update(change)
            fid = RID + f":bad{i}"
            record["findings"][0]["id"] = fid
            self.memory.import_review(record)
            with self.assertRaises(ValueError):
                edit = learn_header(self.memory, fid, self.corrected)
                draft = self.memory.propose(edit)["draft"]
                view = self.memory.review_binding(draft)
                self.memory.confirm_binding(draft, "qa", view["candidate_hash"])

    def test_cli_confirmation_required_even_without_changed_expectations(self):
        self.memory.import_review(snapshot())
        path = self.path.with_suffix(".json")
        path.write_text(json.dumps(self.corrected), encoding="utf-8")
        draft = self.cli("suggest", FID, str(path))["draft"]
        before = self.cli("review-binding", str(draft))
        self.assertIsNone(before["confirmation"])
        self.assertEqual(before["links"]["supporting_log_ids"], ["work:3"])
        self.assertEqual(before["links"]["documents"][0]["log_ids"], ["work:1"])
        confirmed = self.cli("confirm-binding", str(draft), "reviewer",
                             "--accept-candidate", before["candidate_hash"])
        self.assertEqual(confirmed["confirmation"]["confirmed_binding"], before["candidate"])
        self.assertEqual(self.memory.check(self.corrected)["result"], "UNKNOWN")
        self.assertEqual(self.memory.version()[0], 3)

        other = dict(before["candidate"], layout="L3", kind="binding", finding_id=FID)
        draft = self.memory.propose(other)["draft"]
        cases = read(ROOT / "examples" / "3_suite.json")
        cases.append(dict(name="new", query=query(layout="L3"),
                          expect={"result": "NG", "rule.revision": "B", "cell.location": LOCATION}))
        report = self.memory.evaluate(draft, cases)
        self.assertFalse(report["changed_expectations"])
        self.assertIn("unconfirmed_binding", report["errors"])
        with self.assertRaises(ValueError):
            self.memory.approve(draft, cases, "qa")
