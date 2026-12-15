"""DM-4D-1.0 R1 only. Outer verification and publication of shadow records."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

from phase4_io import FLAGS, ROOT, canonical, check, digest, hashed, location, read
from case_control_4d import atomic, run, snapshot_job, transition, verify_record
from case_history_4d import current
from case_scope_4d import DOMAIN, POLICIES, resolve
from demo_cases_4d import code_hashes, protect

ROOT_RUN = location("v04d","run01")
SOURCE = ROOT/"v04d_start/events/r1.txt"
RAW = "db111d9d7e678696599e868d29c2a83b5a9398c32431374986b10bce115ad66b"
PARENT = "87f8382c37b08deabe62a380dd3400e39eca5050291dbac1010d9a5c110267aa"
PROTOCOL = "48878ec87da294806cf61d782845d9767c84aeac7e8a657c648421e489aec3b8"
OUTPUTS = ("V1.json","after_Q1.json","before_Q2.json","r1_audit.json")
SEAL = "r1_seal.json"


def event_only():
    raw = SOURCE.read_bytes()
    check(len(raw)==38 and sha256(raw).hexdigest()==RAW==hashed(SOURCE)
          and raw.isascii() and b"\r" not in raw and raw.count(b"\n")==2 and raw.endswith(b"\n"),
          "R1 transport")
    # The entire transport is pinned. Only the second line carries semantic fields.
    match = re.fullmatch(rb"([A-Za-z0-9]+) (PBN\*) ([BT])",raw.splitlines()[1])
    check(match is not None,"R1 shape")
    key,scope,selector = (part.decode("ascii") for part in match.groups())
    return dict(synthetic=True,event_id=key,scope=scope,selector=selector)


def starting_point():
    w = ROOT_RUN
    c = verify_record(w,"protocol_seal.json",PROTOCOL,hashed(w/"release_tests.json"))
    check(code_hashes()==c["code"] and protect(w)==read(w/"preservation.json"),"previous assets")
    seal = verify_record(w,"initial_seal.json",PARENT,PROTOCOL)
    v0,q1 = read(w/"V0.json"),read(w/"before_Q1.json")
    check(digest(v0)==q1["snapshot_id"]==seal["snapshot_id"] and
          digest(q1)==seal["commitment"] and q1["question"]=="Q1" and not v0["events"],"V0")
    return v0,q1


def head():
    w = ROOT_RUN
    check(hashed(w/"initial_seal.json")==PARENT and hashed(SOURCE)==RAW,"release drift")
    if (w/SEAL).exists():
        return read(w/SEAL)["snapshot_id"]
    seal = verify_record(w,"initial_seal.json",PARENT,PROTOCOL)
    return seal["snapshot_id"]


def projections(state):
    return {p:{s:resolve(state,s,p) if p!="H" else dict(status="always_hold",selector=None)
               for s in DOMAIN} for p in POLICIES}


def compare(old,q1,event,new,q2):
    x = event["selector"]
    spec = q1["alternatives"][x]
    affected = q1["covered_states"]
    check(affected==["PBN1","PBN2"] and event["scope"]==q1["scope"],"scope")
    check(new["stage"]=="V1" and new["parent"]==digest(old) and
          new["events"]==[dict(event,question="Q1",commitment=digest(q1),sequence=1,fixed=old["fixed"])]
          and new["rules"][:-1]==old["rules"] and new["limits"]==old["limits"]
          and new["withdrawn"]==old["withdrawn"] and new["baseline"]==old["baseline"]
          and (new["confirmation_count"],new["additional_coverage"],new["confirmed_state_count"])==(1,2,10),
          "unexpected impact")
    before,after = projections(old),projections(new)
    changes = {}
    for p in POLICIES:
        delta = sorted(s for s in DOMAIN if before[p][s]!=after[p][s])
        check(delta==([] if p in "HK" else affected),"policy impact")
        changes[p] = dict(changed=delta,before={s:before[p][s] for s in affected},
                          after={s:after[p][s] for s in affected})
        check(changes[p]["before"]==q1["policies"][p],"prior vote")
        if p in "UCD":
            for s in affected:
                a = after[p][s]
                check(a["status"]==spec["coarse"]=="confirmed" and
                      a["selector"]==spec["fine"][s]==spec["coarse_selector"]==x and
                      a["hypotheses"]==spec["remaining"] and a["paths"]==[[event["event_id"]]]
                      and a["basis"]=="confirmed","actual vote or evidence")
    check(spec["rejected"]==[k for k in q1["prior_hypotheses"] if k!=x] and
          spec["agrees_with_transfer"]==(old["baseline"]==[x]),"partition")
    check(q2["snapshot_id"]==digest(new) and q2["question"]=="Q2" and q2["scope"]=="PAR1" and
          q2["covered_states"]==["PAR1"] and q2["affected"]==["PAR1","PAR2"] and
          set(q2["alternatives"])=={"B","T"} and len(q2["confirmed"])==10,"next question")
    for choice,impact in q2["alternatives"].items():
        check(impact["remaining"]==[choice] and impact["fine"]=={"PAR1":choice,"PAR2":None}
              and impact["coarse"]=="partial_head" and impact["coarse_selector"] is None,
              "Q2 conditional impact")
    return dict(FLAGS,question="Q1",parent=digest(old),commitment=digest(q1),snapshot_id=digest(new),
                received=event,expected=spec,policies=changes,matched=True,
                unaffected_scopes=len(DOMAIN)-len(affected),numeric_cases_evaluated=0)


def validate_audit(proof,job,result):
    expected = sha256(canonical(job)+b"\n").hexdigest()
    check(proof["hashes"]["input.json"]==expected and proof["result"]==digest(result)
          and proof["exited"] and proof["external_requests"]==0,"worker binding")


def apply_once():
    w = ROOT_RUN
    check(not any((w/k).exists() for k in (*OUTPUTS,SEAL)),"R1 already staged or sealed")
    old,q1 = starting_point()
    event = event_only()
    tx = transition(old,digest(old),q1,event,digest(event),head)
    new,q2 = tx["after"]["state"],tx["after"]["next"]
    report = compare(old,q1,event,new,q2)
    advance_job = dict(action="advance",state=old,head=digest(old),event=event,commit=digest(q1))
    validate_audit(tx["audit"],advance_job,tx["after"])
    validate_audit(tx["replay"],snapshot_job(new,digest(new)),tx["after"])
    audit = dict(FLAGS,parent=PARENT,source=SOURCE.relative_to(ROOT).as_posix(),source_sha256=RAW,
                 bytes=38,encoding="ASCII/LF",projected_fields=sorted(event),event_digest=digest(event),
                 advance=tx["audit"],restore=tx["replay"],independent_replay=True,old_assets_unchanged=True)
    check(starting_point()==(old,q1) and event_only()==event,"input changed")
    current(old,head())
    files = {k:atomic(w,k,v) for k,v in zip(OUTPUTS,(new,report,q2,audit),strict=True)}
    current(old,head())
    return atomic(w,SEAL,dict(FLAGS,parent=PARENT,protocol=PROTOCOL,files=files,stage="V1",
        controller=hashed(Path(__file__).resolve()),source_sha256=RAW,formal_events=1,
        snapshot_id=digest(new),commitment=digest(q2),budget_spent=1,
        transfer_released=False,scoring_released=False,completed=False))


def verify_v1(pin):
    w = ROOT_RUN
    old,q1 = starting_point()
    seal = verify_record(w,SEAL,pin,PARENT)
    check(seal["controller"]==hashed(Path(__file__).resolve()) and seal["source_sha256"]==RAW and
          set(seal["files"])==set(OUTPUTS),"control record")
    new,report,q2,audit = [read(w/k) for k in OUTPUTS]
    check(digest(new)==head()==seal["snapshot_id"] and digest(q2)==seal["commitment"],"V1 pins")
    check(compare(old,q1,event_only(),new,q2)==report,"Q1 divergence")
    result,proof = run(snapshot_job(new,digest(new)))
    check(result["state"]==new and result["next"]==q2 and proof==audit["restore"],"V1 divergence")
    try:
        current(old,head())
    except ValueError:
        pass
    else:
        raise ValueError("old version accepted")
    print("verified",pin)
    print("snapshot",seal["snapshot_id"],"commitment",seal["commitment"])
    for k,h in seal["files"].items():
        print(k,h)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--verify",metavar="R1_SEAL_SHA256")
    args = parser.parse_args()
    verify_v1(apply_once() if args.apply else args.verify)
