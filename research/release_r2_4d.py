"""DM-4D-1.0 R2 only. The pinned prediction program never receives transport data."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

import release_r1_4d as prior
from phase4_io import FLAGS, ROOT, check, digest, hashed, read
from case_control_4d import atomic, run, snapshot_job, transition, verify_record
from case_scope_4d import DOMAIN, POLICIES
from case_history_4d import current

ROOT_RUN = prior.ROOT_RUN
SOURCE = ROOT/"v04d_start/events/r2.txt"
RAW = "d0377612eb9e8d3c2e90189ac8817423b91b9521532918ecf6ec5a3d97bb2382"
PARENT = "72eb1aec92bbc95639c625c9dc583d482f0dd36a4e3acd13de6a1f14d7f538ab"
OUTPUTS = ("V2.json","after_Q2.json","before_Q3.json","r2_audit.json")
SEAL = "r2_seal.json"


def event_only():
    data = SOURCE.read_bytes()
    check(len(data)==38 and sha256(data).hexdigest()==RAW==hashed(SOURCE) and data.isascii()
          and b"\r" not in data and data.count(b"\n")==2 and data.endswith(b"\n"),"R2 transport")
    match = re.fullmatch(rb"([A-Za-z0-9]+) (PAR1) ([BT])",data.splitlines()[1])
    check(match is not None,"R2 fields")
    key,scope,x = (part.decode("ascii") for part in match.groups())
    return dict(synthetic=True,event_id=key,scope=scope,selector=x)


def starting_point():
    prior.starting_point()
    w = ROOT_RUN
    seal = verify_record(w,prior.SEAL,PARENT,prior.PARENT)
    check(seal["controller"]==hashed(Path(prior.__file__).resolve()),"R1 controller")
    old,q2 = read(w/"V1.json"),read(w/"before_Q2.json")
    check(digest(old)==seal["snapshot_id"]==q2["snapshot_id"] and digest(q2)==seal["commitment"]
          and old["stage"]=="V1" and seal["budget_spent"]==1 and q2["cost"]==1
          and q2["question"]=="Q2" and q2["scope"]=="PAR1" and q2["covered_states"]==["PAR1"]
          and q2["affected"]==["PAR1","PAR2"],"Q2 commitment")
    return old,q2


def head():
    check(hashed(SOURCE)==RAW,"R2 drift")
    seal = verify_record(ROOT_RUN,prior.SEAL,PARENT,prior.PARENT)
    if (ROOT_RUN/SEAL).exists():
        return read(ROOT_RUN/SEAL)["snapshot_id"]
    return seal["snapshot_id"]


def compare(old,q2,event,new,q3):
    x = event["selector"]
    spec = q2["alternatives"][x]
    entry = dict(event,question="Q2",commitment=digest(q2),sequence=2,fixed=old["fixed"])
    check(event["scope"]==q2["scope"] and new["stage"]=="V2" and new["parent"]==digest(old)
          and new["events"]==old["events"]+[entry] and new["rules"][:-1]==old["rules"]
          and all(old[k]==new[k] for k in ("fixed","baseline","limits","withdrawn"))
          and (new["confirmation_count"],new["additional_coverage"],new["confirmed_state_count"])==(2,3,11),
          "unexpected history change")
    before,after = prior.projections(old),prior.projections(new)
    report = {}
    pair = q2["affected"]
    for p in POLICIES:
        changed = sorted(s for s in DOMAIN if before[p][s]!=after[p][s])
        expected = [] if p in "HK" else spec["comparison"][p]
        check(changed==expected and not set(changed)-set(pair),"policy scope drift")
        a,b = ({s:table[p][s] for s in pair} for table in (before,after))
        check(a==q2["policies"][p] and b==q3["policies"][p],"votes")
        report[p] = dict(changed=changed,before=a,after=b)
    for p in ("U","D"):
        v = after[p]["PAR1"]
        check(v["status"]==v["basis"]=="confirmed" and v["selector"]==x and
              v["paths"]==[[event["event_id"]]] and v["hypotheses"]==spec["remaining"]==[x]
              and before[p]["PAR2"]==after[p]["PAR2"],"fine scope")
    check({s:after["D"][s]["selector"] for s in pair}==spec["fine"] and
          spec["rejected"]==[v for v in q2["prior_hypotheses"] if v!=x] and
          spec["agrees_with_transfer"]==(before["U"]["PAR1"]["selector"]==x),"Q2 partition")
    for s in pair:
        v = after["C"][s]
        check(v["status"]==spec["coarse"]=="partial_head" and v["confirmed"]==["PAR1"]
              and v["selector"] is spec["coarse_selector"] is None and not v["paths"],"coarse overreach")
    check(q3["snapshot_id"]==digest(new) and q3["question"]=="Q3" and q3["cost"]==1
          and q3["scope"]=="PAR2" and q3["covered_states"]==["PAR2"] and q3["affected"]==pair
          and q3["confirmed"]==dict(q2["confirmed"],PAR1=x) and set(q3["alternatives"])=={"B","T"},
          "Q3 boundary")
    for choice,pred in q3["alternatives"].items():
        check(pred["remaining"]==[choice] and pred["rejected"]==[v for v in ("B","T") if v!=choice]
              and pred["fine"]==dict(PAR1=x,PAR2=choice)
              and pred["coarse"]==("confirmed" if choice==x else "representation_collision")
              and pred["coarse_selector"]==(x if choice==x else None)
              and pred["agrees_with_transfer"]==(new["baseline"]==[choice]),"Q3 forecast")
    return dict(FLAGS,question="Q2",parent=digest(old),commitment=digest(q2),snapshot_id=digest(new),
                received=event,expected=spec,policies=report,matched=True,numeric_cases_evaluated=0,
                unaffected_scopes=len(DOMAIN)-len(pair),newly_confirmed=["PAR1"])


def audit_jobs(old,q2,event,new,q3,advance,restore):
    result = dict(FLAGS,state=new,next=q3)
    job = dict(action="advance",state=old,head=digest(old),event=event,commit=digest(q2))
    prior.validate_audit(advance,job,result)
    prior.validate_audit(restore,snapshot_job(new,digest(new)),result)
    return dict(FLAGS,parent=PARENT,source=SOURCE.relative_to(ROOT).as_posix(),source_sha256=RAW,
                bytes=38,encoding="ASCII/LF",projected_fields=sorted(event),event_digest=digest(event),
                advance=advance,restore=restore,independent_replay=True,old_assets_unchanged=True)


def apply_once():
    w = ROOT_RUN
    check(not any((w/k).exists() for k in (*OUTPUTS,SEAL)),"R2 already staged or sealed")
    old,q2 = starting_point()
    event = event_only()
    tx = transition(old,digest(old),q2,event,digest(event),head)
    new,q3 = tx["after"]["state"],tx["after"]["next"]
    report = compare(old,q2,event,new,q3)
    audit = audit_jobs(old,q2,event,new,q3,tx["audit"],tx["replay"])
    check(starting_point()==(old,q2) and event_only()==event,"input drift")
    current(old,head())
    files = {k:atomic(w,k,v) for k,v in zip(OUTPUTS,(new,report,q3,audit),strict=True)}
    current(old,head())
    return atomic(w,SEAL,dict(FLAGS,parent=PARENT,protocol=prior.PROTOCOL,files=files,stage="V2",
        controller=hashed(Path(__file__).resolve()),source_sha256=RAW,formal_events=2,
        snapshot_id=digest(new),commitment=digest(q3),budget_spent=2,
        transfer_released=False,scoring_released=False,completed=False))


def verify_v2(pin):
    old,q2 = starting_point()
    w = ROOT_RUN
    seal = verify_record(w,SEAL,pin,PARENT)
    check(seal["controller"]==hashed(Path(__file__).resolve()) and seal["source_sha256"]==RAW and
          set(seal["files"])==set(OUTPUTS),"R2 controller")
    new,report,q3,audit = [read(w/k) for k in OUTPUTS]
    check(digest(new)==head()==seal["snapshot_id"] and digest(q3)==seal["commitment"],"V2 pins")
    event = event_only()
    check(compare(old,q2,event,new,q3)==report,"Q2 comparison")
    result,proof = run(snapshot_job(new,digest(new)))
    check(result["state"]==new and result["next"]==q3 and
          audit_jobs(old,q2,event,new,q3,audit["advance"],proof)==audit,"V2 replay")
    for historical in (read(w/"V0.json"),old):
        try:
            current(historical,head())
        except ValueError:
            continue
        raise ValueError("historical snapshot accepted")
    print("verified",pin)
    print("snapshot",seal["snapshot_id"],"commitment",seal["commitment"])
    for name,h in seal["files"].items():
        print(name,h)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--verify",metavar="R2_SEAL_SHA256")
    args = parser.parse_args()
    verify_v2(apply_once() if args.apply else args.verify)
