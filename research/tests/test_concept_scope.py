"""Pure concept-boundary tests plus a restart with inputs only."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from concept_scope import analyze, current, project
from demo_scope import simulate, restart, read
from scope_observations import investigate

ROOT=Path(__file__).resolve().parents[1]
INPUT=ROOT/"v03f2_start/inputs"


def load(name):
    return json.loads((INPUT/(name+".json")).read_text(encoding="utf8"))


class ConceptTests(unittest.TestCase):
    def setUp(self):
        self.model=load("model")
        self.facts=load("facts")
        self.branches={s["id"]:s for s in load("scenarios")}

    def packet(self, name):
        return analyze(self.model,self.facts,self.branches[name])

    def last(self,name):
        return self.packet(name)["history"][-1]

    def test_empty_and_singleton(self):
        packet=self.packet("S04")
        history=packet["history"]
        self.assertEqual([len(s["remaining"]) for s in history],[6,3,2,1])
        self.assertEqual([s["next_question"] for s in history],["Q1","Q2","Q3",None])
        self.assertEqual(history[0]["separated"],dict(Q1=9,Q2=8,Q3=8))
        self.assertEqual(history[-1]["status"],"candidate_only")
        self.assertFalse(packet["permissions"]["publish"])
        self.assertEqual(project(packet)["remaining"],["T1C2"])

    def test_different_causes_and_resolution(self):
        self.assertEqual(self.last("S13")["status"],"hypothesis_gap")
        self.assertEqual(self.last("S14")["status"],"evidence_conflict")
        for name in ("S13","S14","S22","S23"):
            self.assertEqual(set(project(self.packet(name))["states"].values()),{"blocked"})
        self.assertEqual(self.packet("S20")["history"][-2]["status"],"evidence_conflict")
        self.assertEqual(self.last("S20")["status"],"investigating")
        self.assertTrue(self.last("S27")["remaining"])

    def test_purpose_and_scope(self):
        self.assertEqual(project(self.packet("S24"))["states"]["fb"],"novel_candidate")
        self.assertEqual(project(self.packet("S25"))["states"]["fb"],"out_of_scope")
        first,second=self.packet("S24"),self.packet("S25")
        self.assertNotEqual(first["pool"]["T0C0"]["id"],second["pool"]["T0C0"]["id"])
        self.assertEqual(len(self.last("S16")["excluded"]),3)
        for k in self.model["scope"]:
            branch=deepcopy(self.branches["S02"])
            branch["events"][0]["scope"][k]+="x"
            self.assertEqual(len(analyze(self.model,self.facts,branch)["history"][-1]["remaining"]),6)

    def test_withdrawal_and_stale_snapshot(self):
        branch=self.branches["S18"]
        p=self.packet("S18")
        self.assertEqual([len(s["remaining"]) for s in p["history"]],[6,3,1,3])
        early=analyze(self.model,self.facts,dict(branch,events=branch["events"][:1]))
        self.assertEqual(early["history"][-1]["remaining"],p["history"][-1]["remaining"])
        self.assertEqual(early["history"][-1],p["history"][1])
        self.assertFalse(current(early,self.model,self.facts,branch))
        self.assertTrue(current(json.loads(json.dumps(p)),self.model,self.facts,branch))
        p["history"][-1]["remaining"]=[]
        self.assertFalse(current(p,self.model,self.facts,branch))

    def test_independent_duplicate_and_invalid(self):
        self.assertEqual(self.last("S28")["active"],["S28-1","S28-2"])
        self.assertEqual(len(self.last("S21")["active"]),2)
        self.assertEqual(self.last("S22")["status"],"invalid_evidence")
        for k in ("ref","reviewer","quote","id","q","kind","answer"):
            branch=deepcopy(self.branches["S02"])
            branch["events"][0][k]=" "
            self.assertEqual(analyze(self.model,self.facts,branch)["history"][-1]["status"],"invalid_evidence")

    def test_retract_only_active_in_scope(self):
        for change in (dict(target="unknown"),dict(target="S18-1"),dict(target="S18-0",scope=self.branches["S24"]["scope"])):
            branch=deepcopy(self.branches["S18"])
            branch["events"].append(dict(branch["events"][-1],id="new",**change))
            self.assertEqual(analyze(self.model,self.facts,branch)["history"][-1]["status"],"invalid_evidence")

    def test_unknown_and_conditional(self):
        s=self.last("S15")
        self.assertEqual(len(s["remaining"]),6)
        self.assertEqual(len(s["pending"]),2)
        self.assertEqual(s["next_question"],"Q1")
        self.assertEqual(s["actions"]["Q1"],"stop_repeat")
        self.assertEqual(s["actions"]["Q2"],"investigate_condition")
        seq=self.branches["S15"]["events"]
        seq.append(dict(seq[-1],id="conditional-new"))
        self.assertEqual(self.last("S15")["actions"]["Q2"],"stop_repeat")

    def test_scope_of_fact_and_compound_quotes(self):
        p=self.packet("S04")
        self.assertEqual(len(p["facts"]["fc"]["spans"]),2)
        states=project(p)["states"]
        self.assertEqual([states[k] for k in ["fc","fk","fl","fj","ff","fd"]],
                         ["novel_candidate","boundary_pending","boundary_pending","source_conflict","unknown","known"])
        self.facts[0]["probe"]="new"
        self.assertEqual(project(self.packet("S04"))["states"]["fa"],"boundary_pending")

    def test_bad_spans_never_become_unknown(self):
        for span in ([],[[0,0,""]],[[True,2,"膜"]],[[3,7,"一致しない"]]):
            self.facts[0]["spans"]=span
            with self.assertRaises(ValueError):
                self.packet("S14")

    def test_rename_and_reorder(self):
        a=self.packet("S03")
        self.model["axes"]=dict(reversed(list(self.model["axes"].items())))
        self.model["questions"]=dict(reversed(list(self.model["questions"].items())))
        self.facts.reverse()
        self.assertEqual(a,self.packet("S03"))
        self.facts[-1].update(id="symbol",text="🎨緑",spans=[[1,2,"緑"]])
        profiles=self.model["axes"]["T"]["profiles"]
        profiles["X"]=profiles.pop("T1")
        self.assertEqual(project(self.packet("S03"))["states"]["symbol"],"novel_candidate")
        self.assertIn("XC1",self.last("S03")["remaining"])

    def test_reversal_is_not_restoration_of_old_snapshot(self):
        branch=self.branches["S04"]
        earlier=self.packet("S04")
        branch["events"] += [dict(id="undo",kind="retract",scope=branch["scope"],target="S04-2"),
                             dict(branch["events"][-1],id="another")]
        now=self.packet("S04")
        self.assertEqual(project(earlier),project(now))
        self.assertNotEqual(earlier["head"],now["head"])
        self.assertFalse(current(earlier,self.model,self.facts,branch))

    def test_new_purpose_or_parent_means_new_identity(self):
        pool=self.packet("S02")["pool"]
        for k in self.model["scope"]:
            branch=deepcopy(self.branches["S02"])
            branch["scope"][k]+="x"
            changed=analyze(self.model,self.facts,branch)["pool"]
            self.assertTrue(all(pool[n]["id"]!=changed[n]["id"] for n in pool))
        self.model["axes"]["C"]["old"].append("追加")
        self.assertNotEqual(pool,self.packet("S02")["pool"])

    def test_archived_quotes_separate_from_later_reading(self):
        archive=investigate()
        self.assertEqual(archive["confirmed_business_concepts"],0)
        self.assertEqual(len(archive["notes"]),4)
        self.assertEqual(sum(len(a["values"]) for a in archive["definitions"]),12)
        self.assertTrue(all(a["allowed_values"] is None for a in archive["definitions"]))
        original=[r for n in archive["notes"] for r in n["original"]]
        self.assertEqual(len(original),8)
        self.assertEqual(sum(r["row"]["value"] is not None for r in original),1)

    def test_no_scorer_restart_and_hash_change(self):
        with TemporaryDirectory(dir=ROOT) as tmp:
            folder=Path(tmp)/"run"
            simulate(folder)
            self.assertEqual(len(read(folder/"predictions.json")),28)
            self.assertEqual(restart(folder),28)
            with self.assertRaises(FileExistsError):
                simulate(folder)
            with (folder/"histories.json").open("a") as f:
                f.write(" ")
            with self.assertRaises(ValueError):
                restart(folder)

    def test_relabel_entire_experiment_and_tie(self):
        scope=dict(parent="v",purpose="p",form="f",rule="r",target="紙")
        questions={"y":dict(probe="surface",text="しぼを含むか"),
                   "x":dict(probe="ink",text="金色を含むか")}
        model=dict(scope=scope,questions=questions,axes={
            "texture":dict(old=["平滑"],profiles={"Y":dict(surface=True),"N":dict(surface=False)}),
            "colour":dict(old=["青"],profiles={"M":dict(ink=True),"P":dict(ink=False)})})
        source=dict(id="sheet",axis="colour",revision="v1",ref="p1",text="金色の紙",
                    relation="direct",probe="ink",spans=[[0,2,"金色"]])
        branch=dict(id="branch",scope=scope,events=[dict(kind="review",id="r",scope=scope,q="x",
                    answer="include",quote="対象に含む",ref="123",reviewer="fixture")])
        packet=analyze(model,[source],branch)
        first,second=packet["history"]
        self.assertEqual(first["separated"],{"x":4,"y":4})
        self.assertEqual(first["next_question"],"x")
        self.assertEqual(second["next_question"],"y")
        self.assertEqual(second["states"],{"sheet":"novel_candidate"})
        self.assertEqual(model["axes"]["colour"]["old"],["青"])

    def test_id_collision_in_facts_and_unknown_answer_do_not_silently_pass(self):
        with self.assertRaises(ValueError):
            analyze(self.model,self.facts+[self.facts[0]],self.branches["S01"])
        event=self.branches["S02"]["events"][0]
        event["answer"]="maybe"
        self.assertEqual(self.last("S02")["status"],"invalid_evidence")
