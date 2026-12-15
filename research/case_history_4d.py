"""Pure append-only reconstruction. A formal confirmation requires a prior commitment."""
from copy import deepcopy
import re
from phase4_io import FLAGS, check, digest, fields, text
from case_decision_4d import quantity
from case_scope_4d import (DOMAIN, QUESTIONS, POLICIES, POSITION, FIXED, SEEDS, evidence, expand,
                           resolve, initial, rule)


def current(state,head):
    check(head==digest(state),"stale or substituted snapshot")


def identifier(key):
    check(text(key) and re.fullmatch(r"[^\s/\\]{1,128}",key),"bad event ID")


def apply(state,event):
    """One synthetic event. Scheduling is enforced separately by advance()."""
    check(isinstance(event,dict) and event.get("synthetic") is True,"synthetic only")
    eid = event.get("event_id")
    identifier(eid)
    new = deepcopy(state)
    previous = {r["event_id"] for r in state["rules"]}
    used = previous|{e["event_id"] for e in state["events"]}|{"L1"}
    used.update(e["new_rule_id"] for e in state["events"] if "new_rule_id" in e)
    check(eid not in used,"reused ID")
    keys = "event_id synthetic "
    if "selector" in event:
        fields(event,keys+"scope selector")
        new["rules"].append(rule(eid,event["scope"],event["selector"]))
    elif event.get("kind")=="revoke":
        fields(event,keys+"kind target_event_id")
        target = event["target_event_id"]
        check(text(target) and target in previous and target not in state["withdrawn"],"inactive target")
        new["withdrawn"].append(target)
    else:
        fields(event,keys+"kind scope new_rule_id limit_nm replaces")
        rid = event["new_rule_id"]
        identifier(rid)
        check(event["kind"]=="limit" and rid not in used|{eid} and
              quantity(event["limit_nm"],"nm") is not None,"invalid limit")
        for scope in expand(event["scope"]):
            check(new["limits"][scope]["rule_id"]==event["replaces"],"wrong previous rule")
            new["limits"][scope] = dict(rule_id=rid,limit_nm=event["limit_nm"],event_id=eid)
    active = [(r,ids) for r,ids in evidence(new) if ids is not None]
    seeds = {row[0] for row in SEEDS}
    new["additional_coverage"] = len({s for r,_ in active if r["event_id"] not in seeds
                                      for s in expand(r["scope"])})
    new["confirmed_state_count"] = sum(resolve(new,s,"D")["status"]=="confirmed" for s in DOMAIN)
    new["confirmation_count"] += int("selector" in event)
    new["events"].append(deepcopy(event))
    new.update(stage="V"+str(len(new["events"])),parent=digest(state))
    return new


def preview(state):
    n = len(state["events"])
    if n>=len(QUESTIONS):
        return None
    target = QUESTIONS[n]
    full = expand(target)
    affected = expand(target[:3]+"*")
    known = {s:resolve(state,s,"D")["selector"] for s in DOMAIN}
    predictions = {p:{s:resolve(state,s,p) for s in affected} for p in POLICIES}
    for s in affected:
        predictions["H"][s] = dict(status="always_hold",selector=None)
    alternatives = {}
    for x in POSITION:
        # An answer partition is not an event. Do not insert any hypothetical facts.
        projected = {s:x if s in full else known[s] for s in affected}
        values = set(projected.values())
        status = ("partial_head" if None in values else
                  "representation_collision" if len(values)>1 else "confirmed")
        alternatives[x] = dict(remaining=[x],rejected=[a for a in POSITION if a!=x],
                               fine=projected,coarse=status,coarse_selector=x if status=="confirmed" else None,
                               comparison=dict(H="hold",K="unchanged",D=full,U=full,C=affected),
                               agrees_with_transfer=state["baseline"]==[x])
    return dict(FLAGS,question=f"Q{n+1}",scope=target,snapshot_id=digest(state),cost=1,
                covered_states=full,affected=affected,policies=predictions,
                confirmed={s:x for s,x in known.items() if x},prior_hypotheses=POSITION,
                reason="unconfirmed_scope",alternatives=alternatives)


def advance(state,event,head,commit):
    current(state,head)
    n = len(state["events"])
    plan = preview(state)
    check(isinstance(event,dict) and n<5 and commit==(digest(plan) if plan else None),"stage commitment")
    if plan:
        check(event.get("scope")==plan["scope"] and event.get("selector") in POSITION,"question order")
    else:
        check(event.get("kind")==("revoke" if n==3 else "limit"),"wrong action")
    new = apply(state,event)
    new["events"][-1].update(question=plan["question"] if plan else None,
                             commitment=commit,sequence=n+1,fixed=dict(FIXED))
    return new


def restore(state,head):
    current(state,head)
    fresh = initial()
    for event in state["events"]:
        raw = {k:v for k,v in event.items() if k not in ("question","sequence","fixed","commitment")}
        fresh = advance(fresh,raw,digest(fresh),event["commitment"])
    check(digest(fresh)==head,"history diverged")
    return fresh
