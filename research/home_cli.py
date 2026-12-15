"""Synthetic-only home CLI. The model never supplies a rule, observation or decision."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
if __name__=="__main__":
    sys.path.insert(0,str(ROOT))

import home_advisor as advisor
from case_decision_4d import decide
from case_excel_4d import workbook
from case_history_4d import apply
from case_scope_4d import FIXED, initial
from case_sources_4d import observe
from phase4_io import FLAGS, reduced_env

SAMPLES = ("before","moved","unknown-version","new-version","wrong-lot","missing","stale",
           "unconfirmed","head2")
STAGES = ("initial","withdrawn","revised")
DEMO = [("before","initial","P"),("moved","initial","P"),("unknown-version","initial","P"),
        ("new-version","initial","P"),("wrong-lot","initial","P"),("unconfirmed","initial","P"),
        ("moved","withdrawn","P"),("moved","withdrawn","U"),("moved","revised","P"),
        ("moved","revised","U")]


def knowledge(stage):
    # Independent branches: a revocation and a correction of the original limit.
    state = initial()
    if stage=="withdrawn":
        return apply(state,dict(event_id="home-revoke",synthetic=True,kind="revoke",target_event_id="K01"))
    if stage=="revised":
        return apply(state,dict(event_id="home-limit",synthetic=True,kind="limit",scope="PAN1",
                                new_rule_id="home-L2",limit_nm="202",replaces="L1"))
    if stage!="initial":
        raise ValueError("unknown branch")
    return state


def document(sample,purpose):
    if sample not in SAMPLES or purpose not in ("P","U"):
        raise ValueError("synthetic fixtures only")
    lot = "HOME-17"
    revision = {"unknown-version":"","new-version":"2"}.get(sample,"1")
    meta = dict(FIXED,source_revision=revision,case_id="lab-"+sample,lot_id=lot,
                source_id="lab-sheet-"+sample,purpose=purpose,mode="N",
                family="B" if sample=="unconfirmed" else "A",
                head="2" if sample=="head2" else "1",knowledge_as_of="")
    top = [lot,revision,"実測","CD","218","nm","X"]
    bottom = ["HOME-18" if sample=="wrong-lot" else lot,revision,"実測","CD","201","nm","Y"]
    actual = [bottom,top] if sample=="before" else [top,bottom]
    rows = [[lot,revision,"設計値","CD","240","nm",""],*actual,
            [lot,revision,"規定下限表示","CD","200","nm",""]]
    notes = [[lot,"0" if sample=="stale" and key=="Y" else revision,key,quote]
             for key,quote in advisor.NOTES.items() if not (sample=="missing" and key=="Y")]
    return workbook(dict(meta=meta,rows=rows,notes=notes,reverse=False))


def check_case(sample,stage="initial",purpose="P"):
    state = knowledge(stage)
    data = document(sample,purpose)
    book = observe(data)
    book["knowledge_as_of"] = state["stage"]
    row = decide(book,state,"D")
    numeric = row["numeric"]
    if numeric and not (row["grounded"] and row["support_sets"] and row["rule_refs"]):
        raise ValueError("ungrounded numerical claim")
    evidence = []
    for obs,vote in zip(book["measurements"],row["eligibility"]):
        evidence.append(dict(cell=obs["cell"],key=obs["key"],value=obs["value"],unit=obs["unit"],
                             status=obs["status"],eligibility=vote["status"],reason=vote["reason"],
                             notes=obs["notes"],rejected_notes=obs["rejected_notes"]))
    core = {k:row[k] for k in ("scope","scope_status","snapshot_id","hold_reason","grounded",
                               "selected_cell","measurement_nm","limit_nm","numeric","support_sets","rule_refs")}
    return dict(FLAGS,**core,sample=sample,branch=stage,source_revision=book["source_revision"],
                source_sha256=book["source_sha256"],source_id=book["source_id"],lot=book["lot_id"],
                events=state["events"],evidence=evidence,result=numeric["result"] if numeric else "UNKNOWN")


def verify_candidate(row,proposal):
    if not row["grounded"] or type(proposal) is not dict or set(proposal)!={"mark","quote"}:
        return False
    for obs in row["evidence"]:
        if obs["cell"]==row["selected_cell"] and obs["eligibility"]=="eligible":
            return any(obs["key"]==n["key"] and obs["key"]["mark"]==proposal["mark"]
                       and n["quote"]==proposal["quote"] and n["sha256"]==row["source_sha256"]
                       for n in obs["notes"])
    return False


def advise(row,model,runtime):
    if model=="off":
        return dict(model=model,status="disabled",requests=0)
    # Projection contains neither numeric values nor user-supplied strings.
    notes = {n["key"]["mark"]:n["quote"] for obs in row["evidence"] for n in obs["notes"]}
    if notes!=advisor.NOTES or row["scope_status"] in ("revision_mismatch","out_of_scope"):
        return dict(model=model,status="insufficient_source",requests=0)
    if not row["grounded"] or row["scope"][0]!="P":
        return dict(model=model,status="not_applicable",requests=0)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        folder = Path(tmp)
        try:
            run = subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",str(ROOT/"home_advisor.py"),
                                  model,runtime],cwd=folder,env=reduced_env(folder),stdin=subprocess.DEVNULL,
                                 capture_output=True,timeout=120)
            if run.returncode:
                raise ValueError("adapter stopped")
            result = json.loads(run.stdout)
        except (ValueError,subprocess.TimeoutExpired,OSError) as error:
            return dict(model=model,runtime=runtime,status="failed",error=type(error).__name__,
                        requests=None,request_upper_bound=int(model==advisor.MODEL))
    if result["status"]=="candidate":
        result["status"] = ("verified_candidate" if verify_candidate(row,result["candidate"])
                            else "not_supported_for_decision")
    return result


def main():
    parser = argparse.ArgumentParser(description="Domain Memory 家庭用合成試運転",allow_abbrev=False)
    parser.add_argument("action",choices=("demo","check"))
    parser.add_argument("sample",nargs="?",choices=SAMPLES)
    parser.add_argument("--stage",choices=STAGES,default="initial")
    parser.add_argument("--purpose",choices=("P","U"),default="P")
    parser.add_argument("--model",choices=("off","mock",advisor.MODEL),default="mock")
    parser.add_argument("--runtime",choices=("direct","little-agent"),default="direct")
    parser.add_argument("--json",action="store_true")
    args = parser.parse_args()
    if args.action=="demo":
        if args.sample or args.stage!="initial" or args.purpose!="P":
            parser.error("demo uses a fixed sequence")
        plan,focus = DEMO,1
    else:
        if not args.sample:
            parser.error("check requires a synthetic sample")
        plan,focus = [(args.sample,args.stage,args.purpose)],0
    rows = [check_case(*params) for params in plan]
    advice = advise(rows[focus],args.model,args.runtime)
    report = dict(FLAGS,checks=rows,advice=advice,advice_check_index=focus)
    if args.json:
        print(json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2))
    else:
        print("合成試運転  shadow  業務判定・公開不可")
        for row in rows:
            detail = row["hold_reason"]
            if row["numeric"]:
                detail = (f'{row["selected_cell"]}  {row["measurement_nm"]} nm  下限 {row["limit_nm"]} nm'
                          f'  余裕 {row["numeric"]["margin_nm"]} nm  根拠 {",".join(row["rule_refs"])}')
            print(row["sample"],row["branch"],row["scope"],row["result"],detail)
        print("底部候補の照合",rows[focus]["sample"],json.dumps(advice,ensure_ascii=False))
    return 2 if advice["status"]=="failed" else 0


if __name__=="__main__":
    sys.exit(main())
