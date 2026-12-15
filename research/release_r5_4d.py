"""DM-4D-1.0 R5 outer control. One authenticated revision, no case inputs."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

import release_r4_4d as prior
from release_r1_4d import PROTOCOL, projections, validate_audit
from phase4_io import FLAGS, ROOT, check, digest, hashed, read
from case_control_4d import atomic, commit, run, snapshot_job, transition, verify_record
from case_history_4d import current
from case_scope_4d import DOMAIN, POLICIES, expand
from case_decision_4d import quantity
from resume_case import decimal_str

W = prior.W
SOURCE = ROOT/"v04d_start/events/r5.txt"
RAW = "f565046b5f38fd859f4bbc0836d4fa46c4cbd1a1f63657e9c8fbd22b8ba2af68"
PARENT = "1a1067df6631b4c31fd7b76d98769ac5fb66329dc9421af9e0545fff6eeee760"
RECOVERY = "1106507fb9ad8e1abcbdaa514adeab986ce93bef026871d862291cef22449a0e"
SEAL = "r5_seal.json"
OUTPUTS = ("V5.json","after_R5.json","r5_audit.json")


def event_only():
    raw = SOURCE.read_bytes()
    check(len(raw)==61 and sha256(raw).hexdigest()==RAW==hashed(SOURCE) and raw.isascii()
          and b"\r" not in raw and raw.count(b"\n")==2 and raw.endswith(b"\n"),"R5 transport")
    m = re.fullmatch(rb"([A-Za-z0-9]+) limit ([PUSJ][AB][NR][12*]) ([A-Za-z0-9]+) "
                     rb"([0-9]+(?:\.[0-9]+)?) replaces ([A-Za-z0-9]+)",raw.splitlines()[1])
    check(m is not None,"R5 record")
    key,scope,rid,value,old = (x.decode("ascii") for x in m.groups())
    return dict(synthetic=True,event_id=key,kind="limit",scope=scope,new_rule_id=rid,
                limit_nm=value,replaces=old)


def starting_point():
    prior.starting_point()
    seal = verify_record(W,prior.SEAL,PARENT,prior.PARENT)
    recovery = verify_record(W,"r4_verification.json",RECOVERY,PARENT)
    check(seal["controller"]==recovery["original_controller"]==hashed(Path(prior.__file__).resolve())
          and recovery["verifier"]==hashed(ROOT/"verify_r4_4d.py") and recovery["verified"]
          and recovery["forecast_matched"] and recovery["verification_advances"]==0,"R4 verification")
    old,baseline = read(W/"V4.json"),read(W/"before_R5.json")
    check(seal["stage"]==old["stage"]=="V4" and digest(old)==seal["snapshot_id"]
          and seal["budget_spent"]==3 and seal["commitment"] is None and
          baseline==prior.revision_baseline(old) and digest(baseline)==seal["revision_commitment"],
          "revision baseline changed")
    return old,baseline


def head():
    check(hashed(SOURCE)==RAW,"R5 source drift")
    parent = verify_record(W,prior.SEAL,PARENT,prior.PARENT)
    return read(W/SEAL)["snapshot_id"] if (W/SEAL).exists() else parent["snapshot_id"]


def reject_old(latest):
    rejected = []
    for n in range(5):
        version = "V"+str(n)
        state = read(W/(version+".json"))
        for test in (lambda:current(state,latest),lambda:commit(state,digest(state),None,lambda:latest)):
            try:
                test()
            except ValueError:
                continue
            raise ValueError("prior version accepted for current decision")
        rejected.append(version)
    return rejected


def material(old,baseline,event,new,advance,restore):
    job = dict(action="advance",state=old,head=digest(old),event=event,commit=None)
    result = dict(FLAGS,state=new,next=None)
    validate_audit(advance,job,result)
    validate_audit(restore,snapshot_job(new,digest(new)),result)
    impact = prior.check_limit_impact(baseline,old,event,new)
    changed = sorted(s for s in DOMAIN if old["limits"][s]!=new["limits"][s])
    check(changed==sorted(expand(event["scope"]))==sorted(impact["changes"]),"affected scopes")
    check(new["stage"]=="V5" and len(new["events"])==5 and
          sum(e.get("kind")=="limit" for e in new["events"])==1,"revision count")
    votes = projections(new)
    policies = {}
    for p in POLICIES:
        check(votes[p]==baseline["policies"][p],"selection or support drift")
        policies[p] = dict(grounded=[s for s in changed if votes[p][s].get("paths")],
                           unsupported=[s for s in changed if votes[p][s].get("basis")=="unsupported_hypothesis"],
                           held=[s for s in changed if not votes[p][s]["selector"]],
                           projection_digest=digest(votes[p]))
    deltas = {}
    for s,diff in impact["changes"].items():
        a,b = (quantity(diff[k]["limit_nm"],"nm") for k in ("before","after"))
        deltas[s] = decimal_str(a-b)
    report = dict(impact,parent=digest(old),snapshot_id=digest(new),baseline=digest(baseline),
                  received=event,matched=True,policies=policies,selection_unchanged=True,
                  unaffected=[s for s in DOMAIN if s not in changed],
                  margin_delta_nm_if_same_eligible_measurement=deltas,
                  active_evidence=prior.active(new),withdrawn=new["withdrawn"])
    audit = dict(FLAGS,parent=PARENT,source=SOURCE.relative_to(ROOT).as_posix(),source_sha256=RAW,
                 bytes=61,encoding="ASCII/LF",projected_fields=sorted(event),event_digest=digest(event),
                 advance=advance,restore=restore,independent_replay=True,old_assets_unchanged=True,
                 baseline=digest(baseline),revision_count=1,stale_use_and_commit_rejected=reject_old(digest(new)))
    return new,report,audit


def preflight():
    old,baseline = starting_point()
    event = event_only()
    check(all(old["limits"][s]["rule_id"]==event["replaces"] for s in expand(event["scope"]))
          and quantity(event["limit_nm"],"nm") is not None,"not an applicable revision")
    replay,proof = run(snapshot_job(old,digest(old)))
    check(replay==dict(FLAGS,state=old,next=None) and proof==read(W/"r4_audit.json")["restore"],
          "V4 restoration")
    return old,baseline,event


def apply_once():
    check(not any((W/k).exists() for k in (*OUTPUTS,SEAL)),"R5 already staged or sealed")
    code = hashed(Path(__file__).resolve())
    old,baseline,event = preflight()
    tx = transition(old,digest(old),None,event,digest(event),head)
    check(tx["after"]["next"] is None,"unexpected new question")
    new = tx["after"]["state"]
    items = material(old,baseline,event,new,tx["audit"],tx["replay"])
    check(starting_point()==(old,baseline) and event_only()==event and
          code==hashed(Path(__file__).resolve()),"release drift")
    current(old,head())
    files = {k:atomic(W,k,v) for k,v in zip(OUTPUTS,items,strict=True)}
    current(old,head())
    return atomic(W,SEAL,dict(FLAGS,parent=PARENT,protocol=PROTOCOL,files=files,stage="V5",
        controller=code,source_sha256=RAW,formal_events=5,snapshot_id=digest(new),
        revision_baseline=digest(baseline),commitment=None,budget_spent=3,
        transfer_released=False,scoring_released=False,completed=False))


def verify_v5(pin):
    old,baseline = starting_point()
    seal = verify_record(W,SEAL,pin,PARENT)
    check(seal["controller"]==hashed(Path(__file__).resolve()) and seal["source_sha256"]==RAW and
          set(seal["files"])==set(OUTPUTS) and seal["revision_baseline"]==digest(baseline),"R5 controller")
    items = tuple(read(W/k) for k in OUTPUTS)
    new,_,audit = items
    check(digest(new)==head()==seal["snapshot_id"] and seal["commitment"] is None,"V5 pins")
    result,proof = run(snapshot_job(new,digest(new)))
    check(result==dict(FLAGS,state=new,next=None) and
          material(old,baseline,event_only(),result["state"],audit["advance"],proof)==items,"V5 replay")
    check(reject_old(head())==audit["stale_use_and_commit_rejected"],"old head replay")
    return seal


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--verify",metavar="R5_SEAL_SHA256")
    args = parser.parse_args()
    pin = apply_once() if args.apply else args.verify
    result = verify_v5(pin)
    print("verified",pin,"snapshot",result["snapshot_id"])
    for name,h in result["files"].items():
        print(name,h)
