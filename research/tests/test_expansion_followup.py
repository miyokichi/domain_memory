"""No live requests, no manual or scoring data."""
import unittest
from expansion_followup import (aliases, archive, prepare, reservation, make_task,
                                original, source_sha)
from expansion_run import prompt


class FollowupTests(unittest.TestCase):
    def test_labels_do_not_collide(self):
        rows = [dict(id=k,rule="rule"+k,falsifier="test"+k) for k in ("A_B","AB")]
        pair = aliases({"hypotheses":rows},"0"*64)
        self.assertEqual(pair["rules"],[dict(r,id=f"H{i:02}") for i,r in enumerate(rows,1)])
        for bad in ["AB", "___", "x-y", 3, ""]:
            with self.assertRaises(ValueError):
                aliases({"hypotheses":[dict(rows[0],id=bad),rows[1]]},"0"*64)

    def test_only_label_charset_changes(self):
        for bad in [dict(rule=" "),dict(falsifier=None),dict(other="x")]:
            row=dict(id="A_B",rule="text",falsifier="negative")
            row.update(bad)
            with self.assertRaises(ValueError):
                aliases({"hypotheses":[row]},"0"*64)
        with self.assertRaises(ValueError):
            aliases({"hypotheses":[],"unexpected":42},"0"*64)

    def test_real_archive_binding(self):
        a=archive()
        p=prepare(a)
        self.assertEqual(len(p["rules"]),3)
        self.assertEqual(p["mapping"]["source_sha256"],source_sha)
        self.assertEqual(len(a["facts"]),18)
        self.assertEqual(a["facts"]["h6"]["status"],"partial")
        for i,(r,s) in enumerate(zip(p["rules"],original()["hypotheses"]),1):
            self.assertEqual(r,dict(s,id=f"H{i:02}"))
        self.assertNotEqual(source_sha,p["body_sha256"])

    def test_no_answers_falsifiers_or_renumbering(self):
        a=archive()
        p=prepare(a)
        old=make_task("old",p["rules"])
        self.assertEqual(len(old["cards"]),8)
        self.assertEqual(set(old),{"kind","rules","task","cards","symbols"})
        for entry in p["mapping"]["bindings"]:
            self.assertNotIn(entry["model_label"],prompt(old))
        for r in p["rules"]:
            self.assertNotIn(r["falsifier"],prompt(old))
        self.assertNotIn("source",prompt(old))
        self.assertNotIn("answer",prompt(old))
        self.assertEqual([r["id"] for r in make_task("new",p["rules"][1:])["rules"]],["H02","H03"])

    def test_order_and_budget(self):
        for count,stage in [(19,"new"),(20,"old"),(21,"new"),(19,"extract"),(19,"generate")]:
            with self.assertRaises(ValueError):
                reservation(count,stage,"x")
        self.assertEqual(reservation(20,"new","x")["index"],21)
