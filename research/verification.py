"""Phase 3G. Pure shadow evaluation. No database, network or publication."""
from decimal import Decimal, DecimalException, localcontext
from concept_scope import reviews, PENDING
from expansion import decide, digest, question, require, text

POLICIES = ("split","challenge","reserve")
BLOCKED = {"invalid_evidence","evidence_conflict","withdrawn",*PENDING.values()}
DENY = dict(can_publish=False,can_decide=False)


def select(pool, ids, asked, policy, budget, order=None):
    require(policy in POLICIES and type(budget) is int and 0<=budget<=4,"bad policy/budget")
    if not ids or len(asked)>=budget:
        return None
    votes, probes = pool["votes"],pool["probes"]
    priority = sorted(probes) if order is None else order
    require(sorted(priority)==sorted(probes),"bad priority")
    rank = {q:i for i,q in enumerate(priority)}
    current = question(votes,probes,ids,asked)["pairs"]
    initial = question(votes,probes,votes,asked)["pairs"]
    agreed = [q for q in current if decide(votes,ids,q)!="hold"]
    common = [q for q in agreed if decide(votes,votes,q)!="hold"]
    if policy=="reserve" and asked and len(asked)==budget-1 and len(ids)>1 and common:
        return min(common,key=lambda q:(len(probes[q]),rank[q])),"shared"
    if any(current.values()):
        return min(current,key=lambda q:(-current[q],rank[q])),"split"
    if policy=="split" or not agreed:
        return None
    q = min(agreed,key=lambda q:(-initial[q],len(probes[q]),rank[q]))
    return q,("shared" if q in common else "challenge")


def scope_for(pool,world,rule,parent,branch):
    return dict(parent=parent,purpose=world,rule=digest(rule),form=rule["scope"],
                revision=rule["revision"],target="recordability",branch=branch,pool=digest(pool))


def evidence(scope,q,answer):
    item = dict(kind="review",scope=scope,q=q,answer=answer,reviewer="synthetic",
                ref=f"{scope['parent']}#/{scope['purpose']}/{q}",quote=answer)
    return dict(item,id=digest(item))


def snapshot(pool,scope,events):
    active,pending,checks = reviews(events,scope,pool["probes"])
    bad = checks["invalid"] or checks["excluded"] or any(
        e!=evidence(scope,e["q"],e["answer"]) for e in [*active.values(),*pending.values()])
    answers = {}
    for e in active.values():
        answers.setdefault(e["q"],set()).add(e["answer"])
    rejected = {}
    for h,row in pool["votes"].items():
        reasons = [k for k,e in active.items() if row[e["q"]] not in ("unsure",e["answer"])]
        if reasons:
            rejected[h] = reasons
    ids = sorted(pool["votes"].keys()-rejected.keys())
    if bad:
        status = "invalid_evidence"
    elif any(len(a)>1 for a in answers.values()):
        status = "evidence_conflict"
    elif checks["retractions"]:
        status = "withdrawn"
    elif pending:
        status = PENDING[next(iter(pending.values()))["answer"]]
    elif not ids:
        status = "hypothesis_gap"
    else:
        status = "candidate_only" if len(ids)==1 else "investigating"
    return dict(status=status,remaining=ids,rejected=rejected)


def trace(pool,policy,budget,scope,ask,order=None):
    require(scope["pool"]==digest(pool),"wrong pool")
    votes = pool["votes"]
    log,events,asked = [],[],[]
    state = snapshot(pool,scope,events)
    while state["status"] not in BLOCKED:
        selected = select(pool,state["remaining"],asked,policy,budget,order)
        if not selected:
            break
        q,kind = selected
        answer = ask(q)
        asked.append(q)
        events.append(evidence(scope,q,answer))
        state = snapshot(pool,scope,events)
        log.append(dict(q=q,kind=kind,answer=answer,remaining=state["remaining"]))
    ids = [] if state["status"] in BLOCKED else state["remaining"]
    unchecked = sorted(q for q in pool["probes"] if q not in asked and decide(votes,ids,q)!="hold")
    transfer = pool.get("transfer",{})
    cards = sorted(next(iter(transfer.values()),{}))
    body = dict(state,scope=scope,log=log,events=events,unchecked=unchecked,
                transfer={q:decide(transfer,ids,q) for q in cards},**DENY)
    return dict(body,head=digest(body))


def decimal_text(value):
    if value.is_zero():
        return "0"
    s = format(value,"f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def measure(case,rule,state,scope,*,current_head):
    """Only BR1 connects the recordability vote to this synthetic comparison."""
    vote = state["transfer"].get(case["card"],"hold")
    # Keep non-finite raw input auditable without emitting invalid JSON.
    if isinstance(case.get("value"),(float,Decimal)):
        case = dict(case,value=str(case["value"]))
    audit = dict(observation=case["id"],fact_sha256=digest(case),cell=case.get("ref"),
                 card=case["card"],unit=case.get("unit"),raw=case.get("value"),
                 rule=rule["id"],revision=rule["revision"],bridge=rule.get("bridge"),
                 scope=scope,snapshot=state["head"],candidates=state["remaining"],
                 eligibility=vote,minimum_nm=rule["minimum_nm"],**DENY)

    def hold(reason):
        return dict(audit,pair=["HOLD",reason],reason=reason)

    if rule.get("bridge")!="BR1" or case.get("bridge")!=rule["bridge"]:
        return hold("no_bridge")
    if (scope!=state["scope"] or digest(rule)!=scope["rule"] or
            any(case.get(k)!=rule[k] for k in ("scope","revision"))):
        return hold("scope")
    if (case.get("current") is not True or state["status"] in BLOCKED or current_head!=state["head"] or
            state["head"]!=digest({k:v for k,v in state.items() if k!="head"})):
        return hold("stale")
    if case.get("fact")!="complete":
        return hold(case.get("fact") or "unknown")
    if case.get("kind")!="measured" or not text(case.get("ref")):
        return hold("source")
    if case.get("unique") is not True:
        return hold("selection_missing")
    if case.get("unit") not in ("nm","µm"):
        return hold("unit")
    try:
        val = Decimal(str(case.get("value")))
        minimum = Decimal(str(rule["minimum_nm"]))
        if any(not x.is_finite() or x<0 for x in (val,minimum)):
            return hold("value")
        with localcontext() as ctx:
            ctx.prec = max(ctx.prec, max(val.adjusted()+3,minimum.adjusted())-
                           min(val.as_tuple().exponent,minimum.as_tuple().exponent)+2)
            factor = 1000 if case["unit"]=="µm" else 1
            nm = val*factor
            audit.update(factor=factor,measured_nm=decimal_text(nm))
            if vote!="include":
                return hold("not_eligible" if vote=="exclude" else "unresolved")
            margin = nm-minimum
    except (DecimalException,ValueError,OverflowError):
        return hold("value")
    return dict(audit,pair=["OK" if margin>=0 else "NG",decimal_text(margin)],
                reason="at_or_above_minimum" if margin>=0 else "below_minimum")
