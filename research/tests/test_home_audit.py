"""Supplementary known-data checks only. No sealed controller or scoring run."""
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
if __name__=="__main__":
    sys.path.insert(0,str(ROOT))
from phase4_io import read,hashed,digest
from case_excel_4d import workbook
from case_sources_4d import META,observe
from case_decision_4d import decide
from home_record import GATE,PIN

RUN=GATE.parent


def reconstruct(book,rename,reverse):
    meta={k:book[k] for k in META.split()}
    if rename:
        meta.update(case_id="renamed",source_id="different")
    rows,notes=[],[]
    for r in book["references"]+book["measurements"]:
        k=r["key"]
        rows.append([k["lot"],k["revision"],r["role"],r["item"],r["value"],r["unit"],k["mark"] or ""])
        for n in r.get("notes",[])+r.get("rejected_notes",[]):
            nk=n["key"]
            notes.append([nk["lot"],nk["revision"],nk["mark"],n["raw"]])
    return observe(workbook(dict(meta=meta,rows=rows,notes=notes,reverse=reverse)))


def signature(row):
    values=[row[k] for k in ("numeric","measurement_nm","limit_nm","scope","hold_reason","grounded","rule_refs")]
    values.append(sorted((o["key"]["mark"],v["status"],v["reason"],o["cell"]==row["selected_cell"])
                         for o,v in zip(row["source_refs"]["measurements"],row["eligibility"])))
    return values


class Supplement(unittest.TestCase):
    def test_known_22_permutations(self):
        path=RUN/"transfer/bundle/predictions.json"
        self.assertEqual(hashed(path),"0ca90df610a259c11e5cf70e984968c2d75bcbf4d8bb4a9a9eb676e09c00b606")
        rows=read(path)["rows"]
        self.assertEqual(len(rows),660)
        states={v:read(RUN/(v+".json")) for v in {x["knowledge_stage"] for x in rows}}
        cache={}
        for r in reversed(rows):
            state=states[r["knowledge_stage"]]
            self.assertEqual(digest(state),r["snapshot_id"])
            for rename,reverse in [(False,False),(True,False),(False,True),(True,True)]:
                key=(r["case_id"],rename,reverse)
                if key not in cache:
                    cache[key]=reconstruct(r["source_refs"],rename,reverse)
                book=dict(cache[key],knowledge_as_of=r["knowledge_stage"])
                self.assertEqual(signature(decide(book,state,r["policy"])),signature(r))
        self.assertEqual(len(cache),88)

    def test_hash_inventory(self):
        self.assertEqual(hashed(GATE),PIN)
        ledger=read(RUN/"original.json")["files"]
        self.assertEqual(len(ledger),1071)
        for name,(_,pin) in ledger.items():
            path=ROOT/name
            self.assertTrue(path.resolve().is_relative_to(ROOT))
            self.assertNotIn("v04d_start",path.parts)
            self.assertEqual(hashed(path),pin,name)
        gate=read(GATE)
        self.assertEqual(hashed(RUN/"prediction_seal.json"),gate["prediction_seal"])
        for name,pin in read(RUN/"prediction_seal.json")["files"].items():
            self.assertTrue((RUN/name).resolve().is_relative_to(RUN/"transfer"))
            self.assertEqual(hashed(RUN/name),pin)
        for name,pin in gate["files"].items():
            self.assertEqual(hashed(RUN/name),pin)
        for name,pin in read(RUN/"audit_phase4d.json")["verified_sha256"].items():
            self.assertTrue((ROOT/name).resolve().is_relative_to(ROOT))
            self.assertNotIn("v04d_start",Path(name).parts)
            self.assertEqual(hashed(ROOT/name),pin)

if __name__=="__main__":
    unittest.main()
