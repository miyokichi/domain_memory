"""New synthetic cases only. No model server or operational profile."""
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0,str(ROOT))

import home_cli as home
import home_advisor as advisor


def cli(*args):
    return subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","home_cli.py",*args],
                          cwd=ROOT, capture_output=True,timeout=25)


class Trial(unittest.TestCase):
    def test_first_response_digest_and_fence(self):
        proposal=dict(mark="Y",quote=advisor.NOTES["Y"])
        text=json.dumps(proposal,ensure_ascii=False,separators=(",",":"))
        wrapped="```json\n"+text+"\n```"
        self.assertEqual(sha256(wrapped.encode()).hexdigest(),
                         "f0725d527cda32d20ba8758610826786e6b40433143261b40392db4635cd65d8")
        self.assertEqual(advisor.candidate(wrapped),advisor.candidate(text))
        self.assertEqual(advisor.candidate(wrapped),proposal)
        for bad in [wrapped+"\nOK",wrapped+"\n"+wrapped,"extra\n"+wrapped,
                    wrapped.replace("json","python"),text.replace("Y","X"),
                    text.replace("{", '{"mark":"Y",'),text.replace("}",',"approve":true}')]:
            with self.assertRaises(ValueError):
                advisor.candidate(bad)

    def test_query_failure_preserves_deterministic_result(self):
        with patch.object(home.subprocess,"run",side_effect=subprocess.TimeoutExpired("advisor",120)) as run:
            row=home.check_case("moved","revised")
            out=home.advise(row,advisor.MODEL,"little-agent")
            self.assertEqual(out["status"],"failed")
            self.assertEqual(run.call_count,1)
            self.assertEqual(row["numeric"]["result"],"NG")
            for case in ["missing","stale","unknown-version","new-version","wrong-lot"]:
                self.assertEqual(home.advise(home.check_case(case),advisor.MODEL,"little-agent")["requests"],0)
            self.assertEqual(run.call_count,1)

    def test_real_cli(self):
        p=cli("demo","--model","mock","--json")
        self.assertEqual(p.returncode,0,p.stderr)
        out=json.loads(p.stdout)
        self.assertFalse(out["can_decide"] or out["can_publish"])
        self.assertEqual(out["advice"]["requests"],0)
        self.assertEqual(out["advice"]["status"],"verified_candidate")
        self.assertEqual([x["result"] for x in out["checks"]],
                         ["OK","OK","UNKNOWN","UNKNOWN","UNKNOWN","UNKNOWN","UNKNOWN","OK","NG","OK"])
        self.assertTrue(all(r["grounded"]==(r["numeric"] is not None) for r in out["checks"]))

    def test_moved_with_plausible_old_cell(self):
        old=home.check_case("before")
        moved=home.check_case("moved")
        self.assertEqual(old["selected_cell"],"測定結果!E3")
        self.assertEqual(moved["selected_cell"],"測定結果!E4")
        self.assertNotEqual(old["source_sha256"],moved["source_sha256"])
        self.assertEqual(moved["measurement_nm"],"201")
        self.assertEqual(moved["evidence"][0]["value"],"218")
        self.assertEqual(moved["evidence"][0]["cell"],old["selected_cell"])
        self.assertEqual(moved["evidence"][0]["eligibility"],"forbidden")
        self.assertEqual(moved["evidence"][1]["notes"][0]["quote"],advisor.NOTES["Y"])

    def test_version_scope_and_key(self):
        for sample,reason in [("unknown-version","revision_mismatch"),("new-version","revision_mismatch"),
                              ("wrong-lot","wrong_target"),("unconfirmed","unconfirmed"),
                              ("missing","missing"),("stale","stale")]:
            out=home.check_case(sample)
            self.assertEqual(out["hold_reason"],reason,sample)
            self.assertIsNone(out["numeric"])
            self.assertIsNone(out["selected_cell"])

    def test_revoke_and_partial_limit(self):
        withdrawn=home.check_case("moved","withdrawn")
        self.assertEqual(withdrawn["hold_reason"],"withdrawn")
        revised=home.check_case("moved","revised")
        self.assertEqual(revised["numeric"],dict(result="NG",margin_nm="-1"))
        self.assertIn("home-L2",revised["rule_refs"])
        for stage in ("withdrawn","revised"):
            other=home.check_case("moved",stage,"U")
            self.assertEqual(other["limit_nm"],"200")
            self.assertEqual(other["measurement_nm"],"218")
        self.assertEqual(home.check_case("head2","revised")["limit_nm"],"200")
        self.assertEqual(home.check_case("moved")["numeric"]["result"],"OK")

    def test_agent_cannot_forward_context_or_repeat(self):
        from types import SimpleNamespace
        tools=SimpleNamespace(names=lambda: [])
        base=[SimpleNamespace(role="system",content="private"),
              SimpleNamespace(role="user",content=advisor.TASK)]
        client=advisor.Client("mock")
        with self.assertRaises(ValueError):
            client.complete("mock",base+base[1:],tools)
        with self.assertRaises(ValueError):
            client.complete("mock",base,SimpleNamespace(names=lambda:["files"]))
        client.complete("mock",base,tools)
        with self.assertRaises(ValueError):
            client.complete("mock",base,tools)
        self.assertNotIn(b"private",advisor.payload())

    def test_no_unnecessary_bottom_query(self):
        with patch.object(home.subprocess,"run") as run:
            for sample,stage,purpose in [("moved","withdrawn","P"),("unconfirmed","initial","P"),
                                         ("moved","initial","U")]:
                result=home.advise(home.check_case(sample,stage,purpose),advisor.MODEL,"little-agent")
                self.assertEqual(result["requests"],0)
            run.assert_not_called()

    def test_model_cannot_decide(self):
        case=home.check_case("moved","revised")
        for suggestion in [dict(mark="X",quote=advisor.NOTES["X"]),dict(mark="Y",quote="fake"),
                           dict(mark="Y",quote=advisor.NOTES["Y"],result="OK")]:
            self.assertFalse(home.verify_candidate(case,suggestion))
        self.assertFalse(home.verify_candidate(home.check_case("moved","withdrawn"),
                                               dict(mark="Y",quote=advisor.NOTES["Y"])))
        self.assertEqual(case["result"],"NG")

    def test_real_cli_refuses_arbitrary_server(self):
        self.assertNotEqual(cli("check","moved","--model","other").returncode,0)
        self.assertNotEqual(cli("check","moved","--url","http://localhost").returncode,0)

    def test_no_redirect_no_retry(self):
        with patch.object(advisor.http.client,"HTTPConnection") as connection:
            conn=connection.return_value
            conn.getresponse.return_value.status=302
            with self.assertRaises(ValueError):
                advisor.query()
            connection.assert_called_once_with("192.168.11.12",8080,timeout=115)
            self.assertEqual(conn.request.call_count,1)
            packet=json.loads(conn.request.call_args.args[2])
            self.assertEqual(packet["model"],advisor.MODEL)
            self.assertEqual(packet["messages"],[dict(role="user",content=advisor.TASK)])
            self.assertEqual(packet["temperature"],0)
            self.assertNotIn("tools",packet)

    def test_agent_mock(self):
        parent = ROOT.parent.parent if ROOT.name == "research" else ROOT.parent
        if not (parent / "little_agent" / "little_agent" / "agent.py").is_file():
            self.skipTest("optional sibling little_agent not installed")
        p=cli("check","moved","--runtime","little-agent","--model","mock","--json")
        self.assertEqual(p.returncode,0,p.stderr)
        reply=json.loads(p.stdout)
        self.assertEqual(reply["advice"]["status"],"verified_candidate",reply["advice"])
        self.assertTrue(reply["advice"]["agent_ran"])
        self.assertEqual(reply["advice"]["requests"],0)
        self.assertEqual(reply["checks"][0]["result"],"OK")


if __name__=="__main__":
    unittest.main()
