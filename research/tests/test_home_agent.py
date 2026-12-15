import sys
from pathlib import Path
from unittest.mock import patch
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import home_bridge as bridge
import home_store as db
sys.path.insert(0,str(Path(__file__).parent))
import test_home_memory as fixture


class Sessions(unittest.TestCase):
    setUp=fixture.Home.setUp
    cmd=fixture.Home.cmd
    simulate=fixture.Home.simulate

    def test_agent_sessions(self):
        self.cmd()
        def ask(text):
            out=self.cmd("ask",text,"--agent","mock")
            log=out["agent"]
            self.assertTrue(log["verified"],log)
            self.assertEqual(log["tool_calls"][0]["name"],"inspect_cases")
            self.assertEqual(log["requests"],0)
            self.assertEqual(log["agent_turns"],2)
            return out
        first=ask("A01の規定と資料を調べて")
        self.assertTrue(first["question"])
        self.simulate("confirm","PBN1","B")
        other=ask("A02 の判定根拠を知りたい")
        self.assertEqual(other["decision"]["numeric"]["result"],"NG")
        self.assertEqual(self.cmd("restore",str(first["history_id"])),first)
        self.simulate("revoke","E1")
        self.assertTrue(ask("A02の結果は？")["question"])

    def test_batch(self):
        self.cmd()
        result=self.cmd("compare","A01とU01の資料を調べ、寸法と保留理由を教えて","--agent","mock")
        self.assertEqual([x["decision"]["grounded"] for x in result],[False,True])
        self.assertTrue(all(x["agent"]["verified"] for x in result))

    def test_reject_extra_power_and_lies(self):
        for name,params in [("confirm",{"ids":["A01"]}),("inspect_cases",{"ids":["U01"]}),
                            ("inspect_cases",{"ids":["A01"],"approve":True})]:
            with self.assertRaises(ValueError):
                bridge.authorize(name,params,["A01"])
        with self.assertRaises(ValueError):
            bridge.check_note('{"位置":"B","引用":"偽引用"}',"A")
        self.assertEqual(bridge.check_note('{"位置":"B","引用":"対象Viaの底部で測定した平均値。"}',
                                         "対象Viaの底部で測定した平均値。")["position"],"B")

    def test_transport_no_retry(self):
        with patch.object(bridge.http.client,"HTTPConnection") as conn:
            conn.return_value.getresponse.return_value.status=307
            with self.assertRaises(ValueError):
                bridge.remote(["A01"],{})
            self.assertEqual(conn.return_value.request.call_count,1)

if __name__=="__main__":
    unittest.main()
