"""3E.1 only. No remote requests."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch
from investigation import Investigation, initial_context, finish, reproduce
from demo_investigation import Session, schema, settings
from audit_investigation import compact, verify_hashes
from evidence_guard import recheck
from report_investigation import review_questions
from semantic_transfer import digest

from review_response import normalize, archived, replay_direct
from source_meaning import transfer, definitions
from source_reader import inspect_book


class EnvelopeTests(unittest.TestCase):
    def test_plain_and_single_fence(self):
        raw = '{"q":"  原文  "}'
        for wrapper in (" %s ", "```json\r\n%s\r\n```", "```\n%s\n```"):
            obj, log = normalize(wrapper % raw)
            self.assertEqual(obj, {"q":"  原文  "})
            self.assertEqual(log["method"], "single_fence" if wrapper.startswith("`") else "plain")
            self.assertEqual(len(log["raw_sha256"]), 64)
            self.assertEqual(len(log["object_sha256"]), 64)

    def test_never_repair(self):
        for content in (None, "", " ", "[]", "null", "true", "{} {}", '{"a":NaN}',
                        '{"x":{"a":1,"a":2}}', '{"q":1e400}', '{"q":-Infinity}', '{"a":}',
                        "intro {}", "{} end", "```JSON\n{}\n```", "```json\n{}\n```\n```\n{}\n```"):
            with self.subTest(content=content), self.assertRaises(ValueError):
                normalize(content)

    def test_fence_does_not_authorize_wrong_quote(self):
        response = {k:dict(value="改変", quote="改変", reason="合成") for k in ["X1","X2"]}
        parsed, _ = normalize("```json\n"+json.dumps(response)+"\n```")
        with self.assertRaisesRegex(ValueError, "direct quote"):
            transfer(definitions(), inspect_book()[0]["row"], lambda _:parsed)

    def test_replay_no_generation(self):
        archived()
        for i in (1,2,3):
            rows, trace = replay_direct(i)
            self.assertEqual(len(rows),12)
            self.assertEqual(len(trace),8)
            self.assertEqual(sum(t["method"]=="single_fence" for t in trace),7)
            self.assertEqual(sum("features" in r for r in rows),8)


class InvestigationTests(unittest.TestCase):
    def setUp(self):
        self.source = inspect_book()
        self.e = self.source[0]
        self.context = initial_context(self.e["initial"], self.e, "fresh")
        self.args = {k:self.e["initial"][k] for k in ("id","cell")}

    def trial(self, context=None, controlled=True):
        return Investigation(context or self.context, self.e, controlled)

    def test_cache_with_no_xlsx_read(self):
        with patch("investigation.inspect_book",side_effect=AssertionError):
            t = self.trial()
            self.assertEqual(t.request(self.args)["row"], self.e["row"])
            self.assertEqual((t.reads,t.events[0]["kind"]), (0,"reuse"))
        m = self.trial(controlled=False)
        m.request(self.args)
        self.assertEqual(m.reads,1)

    def test_fresh_and_stale_differ_only_in_synthetic_version(self):
        stale = initial_context(self.e["initial"],self.e,"stale")
        self.assertNotEqual(self.context,stale)
        self.assertNotIn("fresh",json.dumps(self.context))
        t = self.trial(stale)
        self.assertIsNone(t.evidence)
        t.request(self.args)
        self.assertEqual(t.reads,1)
        stale["held"]["snapshot"]=self.context["held"]["snapshot"]
        self.assertEqual(stale,self.context)

    def test_changed_held_scope_source_keys_and_note_rejected(self):
        for field in ("purpose","snapshot","sha256","verified","proof"):
            ctx=deepcopy(self.context)
            ctx["held"][field]=None
            self.assertIsNone(self.trial(ctx).evidence)
        for field in ("id","revision","lot","mark","cell","note","quote"):
            ctx=deepcopy(self.context)
            ctx["held"]["row"][field]="other"
            self.assertIsNone(self.trial(ctx).evidence)
        for field in ("purpose","snapshot","source","id","cell","sha256"):
            ctx=deepcopy(self.context)
            ctx[field]="other"
            with self.assertRaises(ValueError):
                self.trial(ctx)

    def test_refused_and_repeat_preserve_evidence(self):
        for wrong in (dict(self.args,cell="other"),self.args):
            t=self.trial(controlled=False)
            t.request(self.args)
            with self.assertRaises(ValueError):
                t.request(wrong)
            self.assertEqual(t.evidence,self.e)
            self.assertEqual(t.reads,1)
            self.assertEqual(t.events[-1]["kind"],"repeat" if wrong==self.args else "off_target")

    def test_failed_execution_is_not_a_hold(self):
        ctx=initial_context(self.e["initial"],None,"empty")
        t=self.trial(ctx)
        with patch("investigation.inspect_book",side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                t.request(self.args)
        self.assertEqual(finish(t.evidence,None)["origin"],"error")
        self.assertEqual(finish(self.e,"")["status"],"error")

    def test_holds_only_with_proof(self):
        for e in self.source[8:]:
            result=finish(e,"")
            self.assertEqual(result["status"],e["row"]["status"])
            self.assertEqual(result["origin"],"harness")
            self.assertTrue(result["failure"])
            unsafe=json.dumps(dict(status=e["row"]["status"],note=None,quote=None,
                                   questions=[],features={"X1":{"value":"asserted"}}))
            self.assertEqual(finish(e,unsafe)["origin"],"harness")

    def test_archived_failures(self):
        a,b=reproduce()
        self.assertEqual([e["kind"] for e in a["actions"]],["read","off_target"])
        self.assertEqual(a["final"]["status"],"not_found")
        self.assertEqual(b["final"]["status"],"conflict")
        self.assertEqual(len(b["evidence"]["matches"]),2)
        self.assertEqual(b["finish"],"stop")
        self.assertEqual(b["body"],"")

    def test_outbound_context_and_only_dedicated_tool(self):
        q = self.e["initial"]
        messages = Session(self.trial(initial_context(q,None,"empty")), initial_context(q,None,"empty"),
                           settings(), None).messages
        self.assertEqual([m["role"] for m in messages],["system","user"])
        self.assertNotIn(self.e["row"]["quote"],str(messages))
        self.assertNotIn("Workspace",str(messages))
        self.assertEqual([s["function"]["name"] for s in schema()],["read_measurement"])

    def test_disjoint_model_intent_and_reads(self):
        trial=dict(trial="t",observation=self.context["id"],initial="fresh")
        a=dict(initial=self.context,attempts=[dict(arguments=self.args,name="read_measurement")],reads=0,
               body="{}",turns=[dict(content="{}")],
               error=None,events=[{}],final=dict(origin="model",status="linked",questions=[]))
        row=compact(trial,a,True)
        self.assertEqual((row["intent"],row["attempts"],row["reads"]),("read",1,0))
        a.update(attempts=[],error="TimeoutError")
        self.assertEqual(compact(trial,a,False)["intent"],"unobserved")
        a.update(error=None)
        self.assertEqual(compact(trial,a,True)["intent"],"skip")

    def test_wire_rejects_unrelated_context(self):
        trial=self.trial()
        session=Session(trial,self.context,settings(),None)
        with self.assertRaises(ValueError):
            verify_hashes(self.context,settings(),dict(events=[dict(request_sha256="changed")],
                                                       actions=[],attempts=[],turns=[]))
        self.assertNotIn("profile",str(session.messages))

    def test_followup_after_model_skip_is_separate_and_requires_current_citation(self):
        from replay_handoff import read
        from review_response import OLD
        stale=initial_context(self.e["initial"],self.e,"stale")
        old=read(OLD/"e3-01.json")["final"]
        raw=dict(initial=stale,body=old,error=None,evidence=None,attempts=[],events=[{}],reads=0,
                 final=finish(None,old))
        result=recheck(raw,self.e)
        self.assertEqual(result["reads"],1)
        self.assertEqual(result["final"]["status"],"linked")
        self.assertEqual(raw["final"]["status"],"error")
        wrong=dict(json.loads(old),note="other")
        self.assertEqual(recheck(dict(raw,body=json.dumps(wrong)),self.e)["final"]["status"],"error")
        self.assertIsNone(recheck(dict(raw,error="TimeoutError"),self.e))
        self.assertIsNone(recheck(dict(raw,initial=self.context),self.e))

    def test_fresh_requires_unchanged_verified_link_even_for_novel(self):
        for e in self.source[4:8]:
            context=initial_context(e["initial"],e,"fresh")
            t=Investigation(context,e,True)
            t.request({k:context[k] for k in ("id","cell")})
            self.assertEqual(t.reads,0)
            with self.assertRaises(ValueError):
                t.request({k:context[k] for k in ("id","cell")})
            self.assertEqual(t.reads,0)

    def test_hold_model_and_harness_split(self):
        e=self.source[-1]
        valid=dict(status=e["row"]["status"],note=None,quote=None,
                   explanation="記号の情報不足",features={},questions=["記号は何か"])
        self.assertEqual(finish(e,json.dumps(valid))["origin"],"model")
        self.assertEqual(finish(e,None,"off_target")["origin"],"harness")
        self.assertEqual(finish(None,json.dumps(valid))["origin"],"error")

    def test_question_review_counts_intents_and_missing_answers(self):
        known=["known","既出","記号","担当"]
        needed=["needed","不足","位置","担当"]
        keys=["位置は？","場所は？","記号は？"]
        labels={digest(["a",q]):v for q,v in zip(keys,[needed,needed,known])}
        stats=[dict(raw=dict(observation="a"), trial=str(i), questions=q)
               for i,q in enumerate([keys,keys[:1],None])]
        r=review_questions(stats,labels)
        self.assertEqual([r[k] for k in ("raw","requested_decisions","distinct_by_observation",
                                         "duplicate","known","unavailable")],[4,2,1,1,1,1])
        self.assertEqual(r["sent"],0)
