"""DM-4D-1.0 R4 only. The withdrawal forecast stays outside the sealed worker."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

import release_r3_4d as prior
from release_r1_4d import projections, validate_audit, PROTOCOL
from phase4_io import FLAGS, ROOT, check, digest, hashed, read
from case_control_4d import atomic, commit, run, snapshot_job, transition, verify_record
from case_scope_4d import DOMAIN, POLICIES, evidence, expand
from case_history_4d import current
from case_decision_4d import quantity

W = prior.W
SOURCE = ROOT/"v04d_start/events/r4.txt"
RAW = "d758039769319dea4c902c46a656efd3696d8159be51ecc296829bc6d3875994"
PARENT = "2bd5e03878afa0b8f0facef41274ba3b6f1bb4f9d3d553d721272c34bb7d7488"
SEAL = "r4_seal.json"
OUTPUTS = ("V4.json","after_R4.json","before_R5.json","r4_audit.json")


def event_only():
    data = SOURCE.read_bytes()
    check(len(data)==41 and sha256(data).hexdigest()==RAW==hashed(SOURCE) and data.isascii()
          and b"\r" not in data and data.count(b"\n")==2 and data.endswith(b"\n"),"R4 transport")
    match = re.fullmatch(rb"([A-Za-z0-9]+) revoke ([A-Za-z0-9]+)",data.splitlines()[1])
    check(match is not None,"R4 fields")
    key,target = (part.decode("ascii") for part in match.groups())
    return dict(synthetic=True,event_id=key,kind="revoke",target_event_id=target)


def starting_point():
    prior.starting_point()
    seal = verify_record(W,prior.SEAL,PARENT,prior.PARENT)
    check(seal["controller"]==hashed(Path(prior.__file__).resolve()),"R3 controller")
    old,plan = read(W/"V3.json"),read(W/"before_R4.json")
    check(digest(old)==seal["snapshot_id"]==plan["snapshot_id"] and
          digest(plan)==seal["withdrawal_commitment"] and seal["commitment"] is None and
          old["stage"]=="V3" and seal["budget_spent"]==3 and not old["withdrawn"] and
          plan["conditional_only"] and plan["selected_target"] is None and
          set(plan["alternatives"])=={r["event_id"] for r in old["rules"]},"R4 commitment")
    return old,plan


def head():
    check(hashed(SOURCE)==RAW,"R4 drift")
    parent = verify_record(W,prior.SEAL,PARENT,prior.PARENT)
    return read(W/SEAL)["snapshot_id"] if (W/SEAL).exists() else parent["snapshot_id"]


def active(state):
    return {a["event_id"]:dict(scope=a["scope"],selector=a["selector"],roots=ids)
            for a,ids in evidence(state) if ids}


def compare(old,plan,event,new):
    target = event["target_event_id"]
    expected = plan["alternatives"][target]
    entry = dict(event,question=None,commitment=None,sequence=4,fixed=old["fixed"])
    check(new["stage"]=="V4" and new["parent"]==digest(old) and new["withdrawn"]==[target]
          and new["events"]==old["events"]+[entry] and new["confirmation_count"]==3
          and all(old[k]==new[k] for k in ("rules","fixed","baseline","limits"))
          and digest(new["limits"])==plan["limits"],"withdrawal history")
    original = active(old)
    direct = expand(original[target]["scope"])
    survivors = active(new)
    check(survivors=={k:v for k,v in original.items() if k!=target} and
          all(target not in row["roots"] for row in survivors.values()),"independent roots")
    before,after = projections(old),projections(new)
    check(digest(before)==plan["before"],"prior projections")
    impacts = {}
    for p in POLICIES:
        a,b = before[p],after[p]
        changes = {s:dict(before=a[s],after=b[s]) for s in DOMAIN if a[s]!=b[s]}
        paths = {s:b[s]["paths"] for s in DOMAIN if b[s].get("paths")}
        lost = [s for s in DOMAIN if a[s]["selector"] and not b[s]["selector"]]
        unsupported = [s for s in DOMAIN if b[s].get("basis")=="unsupported_hypothesis"]
        check(all(set(path)<=set(survivors) for sets in paths.values() for path in sets),"stale path")
        check(not set(direct).intersection(unsupported) and
              all(b[s]["selector"] is None for s in direct),"fallback on withdrawn scope")
        if p in ("U","D"):
            check(lost==direct and set(changes)==set(direct) and
                  all(b[s]["status"]=="withdrawn" and b[s]["basis"]=="none" and not b[s]["paths"]
                      for s in direct),"selective re-hold")
        impacts[p] = dict(changes=changes,remaining_paths=paths,confirmed_count=len(paths),
                          projection_digest=digest(b),lost_selection=lost,unsupported=unsupported)
    actual = dict(**{k:original[target][k] for k in ("scope","selector")},direct_states=direct,
                  surviving_evidence=survivors,policies=impacts,
                  alternative_paths_on_target={s:after["D"][s]["paths"] for s in direct},
                  confirmed_state_count=new["confirmed_state_count"],additional_coverage=new["additional_coverage"])
    check(digest(actual)==digest(expected),"V3 withdrawal prediction mismatch")
    changed = sorted(set().union(*(d["changes"] for d in impacts.values())))
    return dict(FLAGS,parent=digest(old),snapshot_id=digest(new),received=event,forecast=digest(plan),
                expected_digest=digest(expected),actual_digest=digest(actual),actual=actual,matched=True,
                changed_scopes=changed,unaffected_scopes=len(DOMAIN)-len(changed),
                no_unsupported_reuse=True,numeric_cases_evaluated=0)


def revision_baseline(state):
    """Freeze every full scope before any revision is known. No prospective values."""
    votes = projections(state)
    check(set(state["limits"])==set(DOMAIN),"incomplete numeric domain")
    return dict(FLAGS,snapshot_id=digest(state),stage=state["stage"],fixed=state["fixed"],
                withdrawn=state["withdrawn"],active=active(state),rules_digest=digest(state["rules"]),
                budget_spent=state["confirmation_count"],limits=state["limits"],policies=votes,
                eligible_for_comparison={p:[s for s in DOMAIN if votes[p][s]["selector"]]
                                         for p in POLICIES},
                grounded_scopes={p:[s for s in DOMAIN if votes[p][s].get("paths")] for p in POLICIES},
                procedure=dict(entry="release_r4_4d.check_limit_impact",
                    binding="sealed V4 parent and exact previous rule ID at each affected scope",
                    target="exact purpose, family, mode and head, star expands to heads 1 and 2 only",
                    diff="compare all 32 rule records, isolate changed thresholds from version changes",
                    invariant="require identical projections for each policy, roots, withdrawals and votes",
                    numeric="on eligible unique observations only, Decimal nm minus effective limit, OK iff margin >= 0",
                    report="report affected scope and grounded vs unsupported separately, never promote holds"),
                revision_received=False,numeric_cases_evaluated=0)


def check_limit_impact(baseline,old,event,new):
    """Read-only comparator for a later authorized revision. Does not create or accept an event."""
    check(baseline==revision_baseline(old) and event["kind"]=="limit" and event["synthetic"] is True,
          "revision baseline")
    target = expand(event["scope"])
    entry = dict(event,question=None,commitment=None,sequence=len(old["events"])+1,fixed=old["fixed"])
    check(new["parent"]==digest(old) and new["events"]==old["events"]+[entry]
          and new["stage"]=="V"+str(len(new["events"])) and set(new["limits"])==set(DOMAIN)
          and all(new[k]==old[k] for k in old if k not in ("stage","parent","events","limits"))
          and active(new)==baseline["active"] and projections(new)==baseline["policies"],"selection drift")
    changes = {}
    for s in DOMAIN:
        a,b = baseline["limits"][s],new["limits"][s]
        if s not in target:
            check(a==b,"limit changed outside scope")
            continue
        check(a["rule_id"]==event["replaces"] and a["rule_id"]!=event["new_rule_id"] and
              b==dict(rule_id=event["new_rule_id"],limit_nm=event["limit_nm"],event_id=event["event_id"]),
              "wrong replacement")
        left,right = quantity(a["limit_nm"],"nm"),quantity(b["limit_nm"],"nm")
        check(left is not None and right is not None,"invalid limit")
        changes[s] = dict(before=a,after=b,threshold_changed=left!=right,
                          eligible=[p for p in POLICIES if s in baseline["eligible_for_comparison"][p]],
                          grounded=[p for p in POLICIES if s in baseline["grounded_scopes"][p]])
    return dict(FLAGS,changes=changes,unchanged=len(DOMAIN)-len(changes),numeric_cases_evaluated=0)


def reject_history(latest):
    rejected = []
    for n in range(4):
        version = "V"+str(n)
        state = read(W/(version+".json"))
        for test in (lambda:current(state,latest),
                     lambda:commit(state,digest(state),None,lambda:latest)):
            try:
                test()
            except ValueError:
                continue
            raise ValueError("historical snapshot accepted")
        rejected.append(version)
    return rejected


def material(old,plan,event,new,advance,restore):
    result = dict(FLAGS,state=new,next=None)
    job = dict(action="advance",state=old,head=digest(old),event=event,commit=None)
    validate_audit(advance,job,result)
    validate_audit(restore,snapshot_job(new,digest(new)),result)
    report = compare(old,plan,event,new)
    baseline = revision_baseline(new)
    audit = dict(FLAGS,parent=PARENT,source=SOURCE.relative_to(ROOT).as_posix(),source_sha256=RAW,
                 bytes=41,encoding="ASCII/LF",projected_fields=sorted(event),event_digest=digest(event),
                 advance=advance,restore=restore,independent_replay=True,old_assets_unchanged=True,
                 withdrawal_forecast=digest(plan),actual_withdrawals=1,
                 stale_use_and_commit_rejected=reject_history(digest(new)),revision_baseline=digest(baseline))
    return new,report,baseline,audit


def apply_once():
    check(not any((W/k).exists() for k in (*OUTPUTS,SEAL)),"R4 already staged or sealed")
    old,plan = starting_point()
    event = event_only()
    check(event["target_event_id"] in plan["alternatives"],"no matching commitment")
    tx = transition(old,digest(old),None,event,digest(event),head)
    check(tx["after"]["next"] is None,"question budget exhausted")
    new = tx["after"]["state"]
    items = material(old,plan,event,new,tx["audit"],tx["replay"])
    check(starting_point()==(old,plan) and event_only()==event,"input drift")
    current(old,head())
    files = {k:atomic(W,k,v) for k,v in zip(OUTPUTS,items,strict=True)}
    current(old,head())
    return atomic(W,SEAL,dict(FLAGS,parent=PARENT,protocol=PROTOCOL,files=files,stage="V4",
        controller=hashed(Path(__file__).resolve()),source_sha256=RAW,formal_events=4,
        snapshot_id=digest(new),commitment=None,revision_commitment=digest(items[2]),budget_spent=3,
        transfer_released=False,scoring_released=False,completed=False))


def verify_v4(pin):
    old,plan = starting_point()
    seal = verify_record(W,SEAL,pin,PARENT)
    check(seal["controller"]==hashed(Path(__file__).resolve()) and seal["source_sha256"]==RAW and
          set(seal["files"])==set(OUTPUTS),"R4 controller")
    items = tuple(read(W/k) for k in OUTPUTS)
    new,_,baseline,audit = items
    check(digest(new)==head()==seal["snapshot_id"] and digest(baseline)==seal["revision_commitment"]
          and seal["commitment"] is None,"V4 pins")
    result,proof = run(snapshot_job(new,digest(new)))
    check(result==dict(FLAGS,state=new,next=None) and
          material(old,plan,event,result["state"],audit["advance"],proof)==items,"V4 replay")
    check(reject_history(head())==audit["stale_use_and_commit_rejected"],"old head replay")
    print("verified",pin)
    print("snapshot",seal["snapshot_id"],"revision_commitment",seal["revision_commitment"])
    for name,h in seal["files"].items():
        print(name,h)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--verify",metavar="R4_SEAL_SHA256")
    args = parser.parse_args()
    verify_v4(apply_once() if args.apply else args.verify)
