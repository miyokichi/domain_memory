import unittest
from phase4_io import digest
from case_scope_4d import initial, resolve, evidence, rule
from case_history_4d import advance, preview, restore, apply, current
from case_dev_4d import dev_events, dev_stages


class History(unittest.TestCase):
    def test_preview_before_release(self):
        state = initial()
        p = preview(state)
        self.assertEqual((p["question"],p["scope"],p["cost"]),("Q1","PBN*",1))
        self.assertEqual(len(p["covered_states"]),2)
        self.assertEqual(set(p["alternatives"]),{"B","T"})
        self.assertEqual(set(p["policies"]),set("HKUCD"))
        self.assertEqual(p["snapshot_id"],digest(state))
        self.assertFalse(state["events"])

    def test_reject_wrong_question_identity_and_order(self):
        s = initial()
        event = dev_events()[0]
        for pin in [digest(preview(s)), "bad"]:
            with self.assertRaises(ValueError):
                advance(s,event,digest(s),pin)
        with self.assertRaises(ValueError):
            current(s,"0"*64)

    def test_independent_versus_reprint(self):
        s = initial()
        s["rules"] += [rule("copy","PAN*","B","K01"),rule("other","PAN*","B")]
        self.assertEqual(len(resolve(s,"PAN1","D")["paths"]),2)
        s["withdrawn"] = ["K01"]
        self.assertEqual(resolve(s,"PAN1","D")["paths"],[["other"]])
        s["withdrawn"].append("other")
        for p in ("U","D","K","C"):
            self.assertEqual(resolve(s,"PAN1",p)["status"],"withdrawn")
        self.assertEqual(resolve(s,"UAN1","D")["status"],"confirmed")

    def test_cycle_and_dependency(self):
        s = initial()
        s["rules"] += [rule("extra","PBR1","B",requires=["K01"])]
        s["withdrawn"] = ["K01"]
        self.assertEqual(resolve(s,"PBR1","D")["status"],"withdrawn")
        s["rules"][0]["requires"].append("extra")
        with self.assertRaises(ValueError):
            evidence(s)

    def test_revision_is_local(self):
        stages = dev_stages()
        before,after = stages[-2:]
        delta = {k for k in before["limits"] if before["limits"][k]!=after["limits"][k]}
        self.assertEqual(delta,{"UAN1"})
        self.assertEqual(before["limits"]["UAN1"]["rule_id"],"L1")
        self.assertEqual(after["limits"]["UAN1"]["rule_id"],"dev-limit")
        with self.assertRaises(ValueError):
            apply(before,dict(dev_events()[-1],replaces="bogus"))
        with self.assertRaises(ValueError):
            current(before,digest(after))

    def test_conflict_and_withdrawal(self):
        stages = dev_stages()
        self.assertEqual(resolve(stages[3],"PBR1","D")["status"],"evidence_conflict")
        self.assertEqual(resolve(stages[4],"PBR1","D")["status"],"confirmed")
        self.assertEqual(resolve(stages[4],"PBR1","C")["status"],"representation_collision")
        for a,b in zip(stages,stages[1:]):
            self.assertEqual(digest(a),b["parent"])

    def test_events_strict(self):
        event = dev_events()[0]
        for patch in [dict(synthetic=1),dict(event_id="K01"),dict(extra=True),dict(selector="M")]:
            with self.assertRaises(ValueError):
                apply(initial(),dict(event,**patch))
        s = apply(initial(),event)
        with self.assertRaises(ValueError):
            apply(s,event)
        with self.assertRaises(ValueError):
            restore(dict(initial(),baseline=["T"]),digest(initial()))

    def test_restore_six_dev_states(self):
        from case_dev_4d import replay_dev
        for s in dev_stages():
            self.assertEqual(replay_dev(s),s)

    def test_stage_clock_and_conflict(self):
        s = dev_stages()[3]
        self.assertEqual(resolve(s,"PBR1","D")["hypotheses"],[])
        self.assertEqual(s["confirmation_count"],3)
        self.assertEqual(s["additional_coverage"],2)
        self.assertEqual(s["confirmed_state_count"],9)
        self.assertEqual(initial()["confirmed_state_count"],8)

    def test_invalid_revision_does_not_replace(self):
        s = dev_stages()[-2]
        for val in (True, 1.2, "NaN", "-5"):
            with self.assertRaises(ValueError):
                apply(s,dict(dev_events()[-1],limit_nm=val))

    def test_no_unused_reprint_path(self):
        s = initial()
        s["rules"] += [rule("copy","PAN*","B","K01",["K02"])]
        self.assertEqual(resolve(s,"PAN1","D")["paths"],[["K01"]])

    def test_dual_head_one_confirmation(self):
        s = apply(initial(),dict(synthetic=True,event_id="dev-both",scope="PBR*",selector="B"))
        self.assertEqual((s["confirmation_count"],s["additional_coverage"]),(1,2))
        self.assertEqual(resolve(s,"PBR1","C")["paths"],[["dev-both"]])
        lost = apply(s,dict(synthetic=True,event_id="dev-undo",kind="revoke",target_event_id="dev-both"))
        for p in "UCD":
            self.assertEqual(resolve(lost,"PBR2",p)["status"],"withdrawn")
