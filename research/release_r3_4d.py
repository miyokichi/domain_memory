"""DM-4D-1.0 R3 only. Verify the last question and freeze conditional losses of support."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

import release_r2_4d as prior
from release_r1_4d import projections, validate_audit, PROTOCOL
from phase4_io import FLAGS, ROOT, check, digest, hashed, read
from case_control_4d import atomic, run, snapshot_job, transition, verify_record
from case_scope_4d import DOMAIN, POLICIES, evidence, expand
from case_history_4d import current

W = prior.ROOT_RUN
SOURCE = ROOT/"v04d_start/events/r3.txt"
RAW = "ba9a48e6708ef541ec25f131e276eb8eb6b3bd690b572e1fc128e12c97c8e88d"
PARENT = "caf310a5a0d8191b3e3478b520d61ad7a518505c2704172adaf9f45884f644cd"
SEAL = "r3_seal.json"
OUTPUTS = ("V3.json","after_Q3.json","before_R4.json","r3_audit.json")


def event_only():
    data = SOURCE.read_bytes()
    check(len(data)==38 and sha256(data).hexdigest()==RAW==hashed(SOURCE) and data.isascii()
          and b"\r" not in data and data.count(b"\n")==2 and data.endswith(b"\n"),"R3 transport")
    match = re.fullmatch(rb"([A-Za-z0-9]+) (PAR2) ([BT])",data.splitlines()[1])
    check(match is not None,"R3 fields")
    key,scope,x = (part.decode("ascii") for part in match.groups())
    return dict(synthetic=True,event_id=key,scope=scope,selector=x)


def starting_point():
    prior.starting_point()
    seal = verify_record(W,prior.SEAL,PARENT,prior.PARENT)
    check(seal["controller"]==hashed(Path(prior.__file__).resolve()),"R2 controller")
    old,q = read(W/"V2.json"),read(W/"before_Q3.json")
    check(digest(old)==seal["snapshot_id"]==q["snapshot_id"] and digest(q)==seal["commitment"]
          and old["stage"]=="V2" and seal["budget_spent"]==2 and q["cost"]==1
          and q["question"]=="Q3" and q["scope"]=="PAR2" and q["covered_states"]==["PAR2"]
          and q["affected"]==["PAR1","PAR2"],"Q3 commitment")
    return old,q


def head():
    check(hashed(SOURCE)==RAW,"R3 drift")
    parent = verify_record(W,prior.SEAL,PARENT,prior.PARENT)
    return read(W/SEAL)["snapshot_id"] if (W/SEAL).exists() else parent["snapshot_id"]


def compare(old,q,event,new):
    x = event["selector"]
    spec = q["alternatives"][x]
    entry = dict(event,question="Q3",commitment=digest(q),sequence=3,fixed=old["fixed"])
    check(event["scope"]==q["scope"] and new["stage"]=="V3" and new["parent"]==digest(old)
          and new["events"]==old["events"]+[entry] and new["rules"][:-1]==old["rules"]
          and all(old[k]==new[k] for k in ("fixed","baseline","limits","withdrawn"))
          and (new["confirmation_count"],new["additional_coverage"],new["confirmed_state_count"])==(3,4,12),
          "unexpected history change")
    before,after = projections(old),projections(new)
    report = {}
    pair = q["affected"]
    for p in POLICIES:
        changed = sorted(s for s in DOMAIN if before[p][s]!=after[p][s])
        expected = [] if p in "HK" else spec["comparison"][p]
        check(changed==expected and not set(changed)-set(pair),"policy scope drift")
        a,b = ({s:table[p][s] for s in pair} for table in (before,after))
        check(a==q["policies"][p],"Q3 prior votes")
        report[p] = dict(changed=changed,before=a,after=b)
    for p in ("U","D"):
        v = after[p]["PAR2"]
        check(v["status"]==v["basis"]=="confirmed" and v["selector"]==x and
              v["paths"]==[[event["event_id"]]] and v["hypotheses"]==spec["remaining"]==[x]
              and before[p]["PAR1"]==after[p]["PAR1"],"fine scope")
    check({s:after["D"][s]["selector"] for s in pair}==spec["fine"] and
          spec["rejected"]==[v for v in q["prior_hypotheses"] if v!=x] and
          spec["agrees_with_transfer"]==(before["U"]["PAR2"]["selector"]==x),"Q3 partition")
    for s in pair:
        c = after["C"][s]
        check(c["status"]==spec["coarse"] and c["confirmed"]==pair and
              c["selector"]==spec["coarse_selector"] and
              c["votes"]=={k:[v] for k,v in spec["fine"].items()},"coarse projection")
        if c["status"]=="representation_collision":
            check(not c["paths"] and not c["hypotheses"] and c["selector"] is None,
                  "collision must hold")
    return dict(FLAGS,question="Q3",parent=digest(old),commitment=digest(q),snapshot_id=digest(new),
                received=event,expected=spec,policies=report,matched=True,numeric_cases_evaluated=0,
                unaffected_scopes=len(DOMAIN)-len(pair),newly_confirmed=["PAR2"])


def withdrawal_forecast(state):
    """Mask one active confirmation at a time. No event, new stage or future input."""
    original = digest(state)
    base = projections(state)
    active = {r["event_id"]:r for r,ids in evidence(state) if ids}
    options = {}
    for target,r in sorted(active.items()):
        masked = dict(state,withdrawn=[*state["withdrawn"],target])
        surviving = {a["event_id"]:dict(scope=a["scope"],selector=a["selector"],roots=ids)
                     for a,ids in evidence(masked) if ids}
        check(all(target not in row["roots"] for row in surviving.values()),"withdrawn support")
        votes = projections(masked)
        impacts = {}
        for p in POLICIES:
            before,after = base[p],votes[p]
            changes = {s:dict(before=before[s],after=after[s]) for s in DOMAIN if before[s]!=after[s]}
            retained = {s:a["paths"] for s,a in after.items() if a.get("paths")}
            check(not any(target in path for paths in retained.values() for path in paths),"lost root")
            impacts[p] = dict(changes=changes,remaining_paths=retained,
                              confirmed_count=len(retained),projection_digest=digest(after),
                              lost_selection=[s for s in DOMAIN if before[s]["selector"] and not after[s]["selector"]],
                              unsupported=[s for s in DOMAIN if after[s].get("basis")=="unsupported_hypothesis"])
        direct = expand(r["scope"])
        options[target] = dict(scope=r["scope"],selector=r["selector"],direct_states=direct,
            surviving_evidence=surviving,policies=impacts,
            alternative_paths_on_target={s:votes["D"][s]["paths"] for s in direct},
            confirmed_state_count=impacts["D"]["confirmed_count"],
            additional_coverage=len({s for a in state["events"] if a["event_id"] in surviving
                                     for s in expand(a["scope"])}))
    check(digest(state)==original,"forecast mutated state")
    return dict(FLAGS,snapshot_id=original,conditional_only=True,selected_target=None,
                budget_spent=state["confirmation_count"],before=digest(base),limits=digest(state["limits"]),
                alternatives=options,numeric_cases_evaluated=0)


def material(old,q,event,new,advance,restore):
    result = dict(FLAGS,state=new,next=None)
    job = dict(action="advance",state=old,head=digest(old),event=event,commit=digest(q))
    validate_audit(advance,job,result)
    validate_audit(restore,snapshot_job(new,digest(new)),result)
    report = compare(old,q,event,new)
    forecast = withdrawal_forecast(new)
    options = forecast["alternatives"]
    check(len(options)==len(new["rules"])==7,"active targets")
    for key,option in options.items():
        direct = option["direct_states"]
        check(len(option["surviving_evidence"])==6 and
              option["confirmed_state_count"]==12-len(direct) and
              not any(option["alternative_paths_on_target"].values()),"independent roots")
        for p in ("U","D"):
            impact = option["policies"][p]
            check(impact["lost_selection"]==direct and set(impact["changes"])==set(direct) and
                  all(v["after"]["status"]=="withdrawn" for v in impact["changes"].values()),
                  "withdrawn scope or spillover")
    audit = dict(FLAGS,parent=PARENT,source=SOURCE.relative_to(ROOT).as_posix(),source_sha256=RAW,
                 bytes=38,encoding="ASCII/LF",projected_fields=sorted(event),event_digest=digest(event),
                 advance=advance,restore=restore,independent_replay=True,old_assets_unchanged=True,
                 withdrawal_forecast=digest(forecast),actual_withdrawals=0)
    return new,report,forecast,audit


def apply_once():
    check(not any((W/k).exists() for k in (*OUTPUTS,SEAL)),"R3 already staged or sealed")
    old,q = starting_point()
    event = event_only()
    tx = transition(old,digest(old),q,event,digest(event),head)
    check(tx["after"]["next"] is None,"question budget exhausted")
    new = tx["after"]["state"]
    items = material(old,q,event,new,tx["audit"],tx["replay"])
    check(starting_point()==(old,q) and event_only()==event,"input drift")
    current(old,head())
    files = {k:atomic(W,k,v) for k,v in zip(OUTPUTS,items,strict=True)}
    current(old,head())
    return atomic(W,SEAL,dict(FLAGS,parent=PARENT,protocol=PROTOCOL,files=files,stage="V3",
        controller=hashed(Path(__file__).resolve()),source_sha256=RAW,formal_events=3,
        snapshot_id=digest(new),commitment=None,withdrawal_commitment=digest(items[2]),budget_spent=3,
        transfer_released=False,scoring_released=False,completed=False))


def verify_v3(pin):
    old,q = starting_point()
    seal = verify_record(W,SEAL,pin,PARENT)
    check(seal["controller"]==hashed(Path(__file__).resolve()) and seal["source_sha256"]==RAW and
          set(seal["files"])==set(OUTPUTS),"R3 controller")
    items = tuple(read(W/k) for k in OUTPUTS)
    new,_,forecast,audit = items
    check(digest(new)==head()==seal["snapshot_id"] and digest(forecast)==seal["withdrawal_commitment"]
          and seal["commitment"] is None,"V3 pins")
    result,proof = run(snapshot_job(new,digest(new)))
    check(result==dict(FLAGS,state=new,next=None) and
          material(old,q,event_only(),result["state"],audit["advance"],proof)==items,"V3 replay")
    for historical in (read(W/"V0.json"),read(W/"V1.json"),old):
        try:
            current(historical,head())
        except ValueError:
            continue
        raise ValueError("historical snapshot accepted")
    print("verified",pin)
    print("snapshot",seal["snapshot_id"],"withdrawal_commitment",seal["withdrawal_commitment"])
    for name,h in seal["files"].items():
        print(name,h)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--verify",metavar="R3_SEAL_SHA256")
    args = parser.parse_args()
    verify_v3(apply_once() if args.apply else args.verify)
