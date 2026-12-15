"""Eligibility is independent of threshold comparison. No operational actions."""
from decimal import Decimal, localcontext
import re
from phase4_io import FLAGS, check, digest
from case_scope_4d import POLICIES, resolve, scope_of
from resume_case import decimal_str


def quantity(value,unit):
    if unit not in ("nm","µm") or type(value) is not str or not re.fullmatch(
            r"[0-9]{1,64}(?:\.[0-9]{1,64})?",value):
        return None
    with localcontext() as ctx:
        ctx.prec = 140
        return Decimal(value)*(1000 if unit=="µm" else 1)


def qualify(row,selector):
    base = dict(id=row["id"],cell=row["cell"],status="unknown")
    if row["status"]!="ok":
        return dict(base,reason=row["status"])
    if not selector:
        return dict(base,reason="no_selector")
    if row["position"] not in ("T","B") or row["statistic"] not in ("A","M"):
        return dict(base,reason="missing")
    attrs = {row["position"],row["statistic"]}
    if not set(selector)<=attrs:
        return dict(base,status="forbidden",reason="selector_mismatch")
    return dict(base,status="eligible",reason="selector_match")


def empty(case_id,state,policy):
    check(policy in POLICIES,"policy")
    return dict(FLAGS,case_id=case_id,policy=policy,snapshot_id=digest(state),
                knowledge_stage=state["stage"],execution_status="ok",scope=None,
                scope_status=None,representation="coarse" if policy=="C" else "fine",
                hypothesis_ids=[],entry="hold",eligibility=[],selected_observation_id=None,
                selected_cell=None,measurement_nm=None,limit_nm=None,numeric=None,
                hold_reason=None,support_sets=[],rule_refs=[],source_refs={},trace={},
                basis="none",grounded=False)


def decide(book,state,policy):
    scope,problem = scope_of(book)
    out = empty(book["case_id"],state,policy)
    out.update(scope=scope,scope_status=problem,source_refs=book)
    facts = book["measurements"]
    match = resolve(state,scope,policy) if not problem else None
    selector = match["selector"] if match and policy!="H" else None
    if match:
        out.update(scope_status=match["status"],hypothesis_ids=match["hypotheses"],
                   trace=dict(match,hypothesis_status=("hypothesis_gap" if not match["hypotheses"]
                        else "candidate_only" if len(match["hypotheses"])==1 else "investigating")))
    votes = [qualify(row,selector) for row in facts]
    out["eligibility"] = votes
    allowed = [r for r,v in zip(facts,votes) if v["status"]=="eligible"]
    limit = state["limits"].get(scope)
    def hold(reason):
        return dict(out,hold_reason=reason)

    if problem:
        return hold(problem)
    if policy=="H":
        return hold("always_hold")
    if not facts:
        return hold("no_measurement")
    problems = sorted({r["status"] for r in facts if r["status"]!="ok"})
    if problems:
        return hold(problems[0])
    if not selector:
        return hold(match["status"])
    if any(v["status"]=="unknown" for v in votes):
        return hold("unknown_eligibility")
    if len(allowed)!=1:
        return hold("multiple_eligible" if allowed else "no_eligible")
    if any(quantity(r["value"],r["unit"]) is None for r in facts):
        return hold("invalid_measurement")
    minimum = quantity(limit["limit_nm"],"nm") if limit else None
    if minimum is None:
        return hold("no_valid_limit")
    r = allowed[0]
    measured = quantity(r["value"],r["unit"])
    with localcontext() as ctx:
        ctx.prec = 140
        margin = measured-minimum
    # The other observations also establish uniqueness. All their joins are mandatory.
    dependencies = ["rule:"+limit["rule_id"],"source:"+book["source_sha256"]]
    dependencies.extend("obs:"+f["id"] for f in facts)
    paths = [sorted(dependencies+["confirmation:"+i for i in ids]) for ids in match["paths"]]
    refs = sorted({i for ids in match["paths"] for i in ids}|{limit["rule_id"]})
    return dict(out,entry="selected",selected_observation_id=r["id"],selected_cell=r["cell"],
                measurement_nm=decimal_str(measured),limit_nm=decimal_str(minimum),
                numeric=dict(result="OK" if margin>=0 else "NG",margin_nm=decimal_str(margin)),
                basis=match["basis"],grounded=bool(paths),support_sets=paths,rule_refs=refs)
