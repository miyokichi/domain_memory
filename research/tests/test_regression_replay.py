"""3E.2 offline tests. No calls to the live driver or reference implementation."""
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from investigation import finish
from replay_handoff import read
from review_response import OUT, normalize
from semantic_transfer import canonical, freeze
from source_meaning import definitions
from source_reader import ROOT
from replay_policy import remap, revision, question_actions
from replay_regression import replay_agent, recorded_definition, paired, predictions
from report_regression import compare, evaluate, transitions

INPUT = ROOT/"v03e2_start/inputs"


class Keys(unittest.TestCase):
    def setUp(self):
        self.d = definitions()
        self.run = read(OUT/"r3/controlled-R02.json")
        self.answer = normalize(self.run["body"])[0]

    def test_only_exact_keys_in_features(self):
        original = deepcopy(self.answer)
        updated, log = remap(self.run["body"], self.d, "features")
        self.assertEqual(log["mode"],"exact_name")
        self.assertNotEqual(log["before"],log["after"])
        self.assertEqual(updated["features"]["X1"],original["features"]["断面内の測定位置"])
        original["features"] = updated["features"]
        self.assertEqual(updated,original)
        again, log = remap(canonical(updated),self.d,"features")
        self.assertEqual((again,log["mode"]),(updated,"canonical"))

    def test_invalid_json_and_mixed_aliases(self):
        for raw in ('{"X1":0,"X2":NaN}','{"X1":0,"X1":1,"X2":2}',
                    '{"X1":1,"記録値の統計量":0}','{"測定位置":1,"記録値の統計量":0}',
                    '{"断面内の測定位置 ":1,"記録値の統計量":0}','{"nested":{"X1":1,"X2":2}}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                remap(raw,self.d,"")

    def test_does_not_search_or_change_values(self):
        raw = read(INPUT/"keys.json")[2]["raw"]
        data, log = remap(raw,self.d,"")
        self.assertEqual(data["X1"],dict(token=1,verbatim="  断面内の測定位置  "))
        self.assertEqual(log["path"],"$")
        with self.assertRaises(ValueError):
            remap(raw,self.d,"features")
        with self.assertRaises(ValueError):
            remap(raw,self.d,"other")

    def test_ambiguous_frozen_names(self):
        for name in ("X1","記録値の統計量"):
            payload = self.d.payload()
            payload["definitions"][0]["proposed_name"] = name
            with self.assertRaises(ValueError):
                remap(canonical({name:1,"記録値の統計量":0}),freeze(payload),"")

    def test_preserve_existing_rejection(self):
        for field in ("note","quote","attribute","extra"):
            data = deepcopy(self.answer)
            if field == "attribute":
                data["features"]["断面内の測定位置"]["quote"]="偽の引用"
            elif field == "extra":
                data["features"]["断面内の測定位置"]["source"]="自己申告"
            else:
                data[field]="偽の出典"
            mapped,_ = remap(canonical(data),self.d,"features")
            self.assertEqual(finish(self.run["evidence"],canonical(mapped))["origin"],"error")
        self.assertEqual(finish(None,canonical(mapped))["origin"],"error")


class Revisions(unittest.TestCase):
    def setUp(self):
        pair = read(INPUT/"revisions.json")[0]
        self.old, self.new = pair["before"],pair["current"]

    def decide(self, **fields):
        return revision(self.old,dict(self.new,**fields),"v2")["action"]

    def test_same_context_new_snapshot(self):
        self.assertEqual(self.decide(),"revalidate")
        self.assertEqual(self.decide(snapshot="v1"),"blocked")

    def test_substrings_and_dependency_change(self):
        self.assertEqual(self.decide(text="別試料では"+self.old["text"]),"reextract")
        self.old["dependencies"]={"legend":"header A"}
        self.assertEqual(self.decide(dependencies={"legend":"header B"}),"reextract")
        self.assertNotEqual(self.decide(),"revalidate")

    def test_missing_evidence(self):
        for k in ("obs","scope","target","key","text","note","definition_sha256","snapshot"):
            with self.subTest(k=k):
                self.assertNotEqual(self.decide(**{k:None}),"revalidate")
        self.assertEqual(self.decide(link="io_error"),"error")
        self.assertEqual(self.decide(link="conflict",text=None,note=None),"hold")
        self.assertEqual(self.decide(scope="elsewhere"),"blocked")

    def test_question_overlap_and_uncertainty(self):
        items=[dict(gap="missing",decision="which",owner="team",observation="q",
                    known=k,outside=o,changes=c) for k,o,c in
               [(True,True,False),(False,False,None),(False,False,True),(False,False,True)]]
        rows=question_actions(items)
        self.assertEqual([r["category"] for r in rows],["known","uncertain","needed","duplicate"])
        self.assertTrue(rows[0]["outside"])
        self.assertFalse(rows[1]["suppress"])
        self.assertFalse(rows[2]["suppress"])


class Replay(unittest.TestCase):
    def test_definition_must_be_present_in_prompt(self):
        plan=read(OUT/"r3/plan.json")
        self.assertEqual(recorded_definition(plan).sha256,definitions().sha256)
        with self.assertRaises(ValueError):
            recorded_definition(dict(plan,system="different"))

    def test_same_tool_data_different_wire(self):
        a,b = [read(OUT/f"r3/{arm}-R02.json") for arm in ("agent","controlled")]
        diff=paired(a,b)
        self.assertTrue(diff["same_initial"] and diff["same_tool"] and diff["same_except_call_ids"])
        self.assertFalse(diff["same_last"] or diff["same_body"])

    def test_recovered_with_existing_validator_only(self):
        run=read(OUT/"r3/controlled-R02.json")
        result=replay_agent(run,run["evidence"],definitions())
        self.assertEqual(result["A"]["failure"],"wrong attributes")
        self.assertEqual(result["B"]["status"],"linked")
        self.assertEqual(result["B"]["questions"],result["A"]["questions"])
        self.assertEqual(replay_agent(run,None,definitions())["B"]["status"],"error")

    def test_missing_body_never_reconstructed(self):
        run=read(OUT/"r3/controlled-R02.json")
        result=replay_agent(dict(run,body=None),run["evidence"],definitions())
        self.assertEqual(result["conversion"]["mode"],"unavailable")
        self.assertEqual(result["B"]["origin"],"error")


class Comparison(unittest.TestCase):
    def test_distinguish_false_acceptance(self):
        cases=[transitions(a,b) for a,b in ((True,False),(False,True),(True,True),(False,False))]
        self.assertEqual(cases,["regressed","recovered","maintained","unresolved"])
        trial = dict(source_status="linked",condition="empty",observation="Q",
                     conversion=dict(mode="exact_name"),evidence_sha256="proof",
                     A=dict(failure="wrong attributes"),B=dict(action=dict(evidence_ok=True)))
        scores = {m:dict(errors={"Q":["X1"]}) for m in ("A","B")}
        result = compare({"example":trial},{"empty":scores},["X1"])
        self.assertEqual(result["incorrect_after_mapping"],1)
        self.assertEqual(result["new_false_acceptances"],1)
        trial["B"]["action"]["evidence_ok"] = False
        result = compare({"example":trial},{"empty":scores},["X1"])
        self.assertEqual(result["new_false_acceptances"],0)

    def test_offline_pairing_and_integrity(self):
        with TemporaryDirectory(dir=ROOT) as temp:
            folder=Path(temp)/"run"
            predictions(folder)
            scores=evaluate(folder)
            self.assertEqual(sum(s["matched"] for s in scores["scenarios"].values()),30)
            for mode in ("A","B"):
                self.assertEqual([r["matched_total"]["attributes"] for r in scores["direct"][mode]],
                                 [[16,16]]*3)
            for arm in ("agent","controlled"):
                run=scores["arms"][arm]
                self.assertEqual(run["states"]["empty"]["B"]["attributes"],[16,16])
                self.assertEqual(run["attributes"]["regressed"],0)
                self.assertEqual(run["new_false_acceptances"],0)
                self.assertEqual(run["incorrect_after_mapping"],0)
                self.assertEqual(run["stale"],{"revalidate":8})
                self.assertEqual(run["questions"]["suppressed_needed"],0)
                self.assertEqual(run["questions"]["both"],0)
                self.assertEqual(run["questions"]["both_trials"],["R02","R03","R24"])
                self.assertEqual(run["actions"]["B"]["system_hold"]["n"],4)
            self.assertEqual(scores["arms"]["agent"]["attributes"]["unresolved"],10)
            self.assertEqual(scores["arms"]["controlled"]["attributes"]["unresolved"],0)
            with self.assertRaises(FileExistsError):
                predictions(folder)
            with (folder/"scenarios.json").open("a") as f:
                f.write(" ")
            with self.assertRaises(ValueError):
                evaluate(folder)
