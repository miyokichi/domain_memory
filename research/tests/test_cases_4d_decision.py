import unittest
from case_dev_4d import example, generate
from case_sources_4d import observe
from case_scope_4d import initial, resolve, rule, POLICIES
from case_decision_4d import decide


class Decision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.books = {k:observe(generate(example(k))) for k in ("P01","P02","P03")}

    def run_case(self, name="P01", policy="D", state=None, **updates):
        book = dict(self.books[name],**updates)
        return decide(book,initial() if state is None else state,policy)

    def test_examples(self):
        for name,usage,result,margin in [("P01","P","NG","-9"),("P01","U","OK","15"),
                                        ("P02","S","NG","-7"),("P03","J","OK","3")]:
            row = self.run_case(name,purpose=usage)
            self.assertEqual(row["numeric"],dict(result=result,margin_nm=margin))
            self.assertTrue(row["grounded"] and row["support_sets"])
            self.assertFalse(row["can_decide"] or row["can_publish"])
            self.assertEqual(sum(x["status"]=="eligible" for x in row["eligibility"]),1)

    def test_no_notes_no_policy_and_no_limit(self):
        cases = [dict(initial(),rules=[]),dict(initial(),limits={})]
        for state in cases:
            self.assertIsNone(self.run_case(state=state)["numeric"])
        a = example("P01")
        a["notes"] = []
        book = observe(generate(a))
        for p in POLICIES:
            self.assertIsNone(decide(book,initial(),p)["numeric"])

    def test_decimal_boundary_and_display(self):
        a = example("P01")
        a["rows"][-1][4:6] = ["0.200","µm"]
        a["rows"][2][4] = "999"
        out = decide(observe(generate(a)),initial(),"D")
        self.assertEqual(out["numeric"],dict(result="OK",margin_nm="0"))
        self.assertEqual(out["limit_nm"],"200")
        self.assertEqual(out["source_refs"]["references"][-1]["value"],"999")

    def test_ambiguous_even_equal(self):
        for val in ["191","230"]:
            a = example("P01")
            a["rows"].append(a["rows"][-1].copy())
            a["rows"][-1][4] = val
            self.assertEqual(decide(observe(generate(a)),initial(),"D")["hold_reason"],"multiple_eligible")

    def test_forbidden_design_invalid_note_or_unit(self):
        for kind in ("forbidden","design","unit","missing_position","stat_target","bad_value"):
            a = example("P01")
            if kind=="forbidden": a["rows"].pop()
            if kind=="design": a["rows"]=a["rows"][:1]
            if kind=="unit": a["rows"][-1][5]="mm"
            if kind=="bad_value": a["rows"][-1][4]="Infinity"
            if kind=="missing_position": a["notes"][0][3]="対象Viaの平均値。"
            if kind=="stat_target": a["notes"][0][3]="対象Viaの上部で測定した別Viaの最小値。"
            book = observe(generate(a))
            for p in POLICIES:
                row = decide(book,initial(),p)
                self.assertIsNone(row["numeric"])
                self.assertIsNone(row["selected_cell"])

    def test_fixed_and_missing_scope(self):
        for k in ("line","product","process","head","family","mode","source_revision",
                  "format_revision","purpose","effective_date"):
            for p in POLICIES:
                self.assertIsNone(self.run_case(policy=p,**{k:""})["numeric"])
        self.assertEqual(self.run_case(head="3")["scope_status"],"unknown_head")

    def test_unsupported_is_not_grounded(self):
        for p in POLICIES:
            r = self.run_case(policy=p,family="B",mode="R")
            self.assertEqual(r["numeric"] is not None,p=="U")
            if p=="U":
                self.assertEqual(r["basis"],"unsupported_hypothesis")
                self.assertFalse(r["grounded"] or r["support_sets"])
        self.assertIsNone(self.run_case(policy="U",purpose="J",family="B")["numeric"])

    def test_coarse_fine_and_same_scope(self):
        state = initial()
        state["rules"].append(rule("dev1","PBR1","T"))
        for p in ("K","C"):
            self.assertIsNone(self.run_case(policy=p,state=state,family="B",mode="R")["numeric"])
        self.assertIsNotNone(self.run_case(state=state,family="B",mode="R")["numeric"])
        state["rules"].append(rule("dev2","PBR2","B"))
        self.assertEqual(resolve(state,"PBR1","C")["status"],"representation_collision")
        self.assertEqual(resolve(state,"PBR1","D")["selector"],"T")
        self.assertEqual(resolve(state,"PBR2","D")["selector"],"B")
        state["rules"].append(rule("dev3","PBR1","B"))
        for p in ("U","C","D"):
            self.assertEqual(resolve(state,"PBR1",p)["status"],"evidence_conflict")
        self.assertEqual(resolve(state,"PBR2","D")["selector"],"B")

    def test_no_candidate_and_hypothesis_scope(self):
        self.assertEqual(resolve(initial(),"PBR2","D")["hypotheses"],["B","T"])
        self.assertEqual(resolve(initial(),"PBR2","U")["hypotheses"],["B"])
        self.assertEqual(resolve(initial(),"PAN2","D")["hypotheses"],["B"])
        self.assertIsNone(self.run_case(policy="H")["numeric"])

    def test_lost_evidence_and_local_revision(self):
        from case_history_4d import apply
        from case_dev_4d import dev_stages
        missing = apply(initial(),dict(event_id="dev-drop",synthetic=True,
                        kind="revoke",target_event_id="K01"))
        for p in ("K","D","C","U"):
            self.assertIsNone(self.run_case(state=missing,policy=p)["numeric"])
            self.assertEqual(self.run_case(state=missing,policy=p,purpose="U")["numeric"]["margin_nm"],"15")
            revised = dev_stages()[-1]
            self.assertEqual(self.run_case(state=revised,policy=p,purpose="U")["numeric"]["margin_nm"],"-2")
            self.assertEqual(self.run_case(state=revised,policy=p,purpose="U",head="2")["numeric"]["margin_nm"],"15")
            self.assertEqual(self.run_case(state=revised,policy=p)["numeric"]["margin_nm"],"-9")

    def test_missing_head_and_wrong_target(self):
        spec = example("P01")
        del spec["meta"]["head"]
        book = observe(generate(spec))
        self.assertEqual(decide(book,initial(),"U")["scope_status"],"unknown_head")
        a = example("P03")
        a["rows"][-1][3] = "different"
        self.assertIsNone(decide(observe(generate(a)),initial(),"D")["numeric"])

    def test_renaming_layout_and_scale(self):
        a = example("P01")
        a["meta"].update(case_id="unrelated",source_id="other")
        a["reverse"] = True
        a["rows"][-1][4] = "218"
        a["rows"][-2][4] = "181"
        changed = decide(observe(generate(a)),initial(),"D")
        self.assertEqual(changed["numeric"],dict(result="OK",margin_nm="18"))
        self.assertEqual(changed["trace"]["selector"],"B")
