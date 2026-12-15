"""Closed synthetic domain. Purpose partitions knowledge, it is not a learned feature."""
from itertools import product
import re
from phase4_io import FLAGS, check, text

FIXED = dict(product="VIA-SIM", process="CD-CHECK", line="L1", format_revision="1",
             source_revision="1", effective_date="2026-12-01")
POLICIES = dict(H="always_hold", K="initial_scope_only", U="unique_transfer",
                C="coarse_scope", D="refined_scope")
QUESTIONS = ["PBN*","PAR1","PAR2"]
DOMAIN = ["".join(row) for row in product("PUSJ","AB","NR","12")]
SEEDS = [("K01","PAN*","B"),("K02","UAN*","T"),("K03","SAN*","M"),("K04","JAN*","BM")]
POSITION = ["B","T"]


def expand(scope):
    check(text(scope) and re.fullmatch(r"[PUSJ][AB][NR][12*]",scope),"scope")
    return [s for s in DOMAIN if s==scope or (scope.endswith("*") and s[:3]==scope[:3])]


def rule(key,scope,selector,source=None,requires=()):
    expand(scope)
    check(text(key) and selector in (POSITION if scope[0]=="P" else
          {"U":["T"],"J":["BM"],"S":["M"]}[scope[0]]),"selector")
    return dict(event_id=key,scope=scope,selector=selector,source=source or key,
                requires=list(requires))


def initial():
    rules = [rule(*seed) for seed in SEEDS]
    baseline = [x for x in POSITION if all(r["selector"]==x for r in rules if r["scope"]=="PAN*")]
    return dict(FLAGS,fixed=dict(FIXED),rules=rules,withdrawn=[],limits={
        s:dict(rule_id="L1",limit_nm="200") for s in DOMAIN},baseline=baseline,
        stage="V0",parent=None,events=[],confirmation_count=0,additional_coverage=0,
        confirmed_state_count=sum(len(expand(r["scope"])) for r in rules))


def scope_of(meta):
    parts = [meta[k] for k in ("purpose","family","mode","head")]
    scope = "".join(parts)
    if any(meta[k]!=v for k,v in FIXED.items()):
        reason = ("revision_mismatch" if any(meta[k]!=FIXED[k] for k in
                  ("source_revision","format_revision","effective_date")) else "out_of_scope")
    elif parts[-1] not in ("1","2"):
        reason = "unknown_head"
    elif not all(len(v)==1 for v in parts) or scope not in DOMAIN:
        reason = "out_of_scope"
    else:
        return scope,None
    return scope,reason


def evidence(state):
    """Collapse copies onto the original evidence path. Dependencies are conjunctive."""
    known = {r["event_id"]:r for r in state["rules"]}
    check(len(known)==len(state["rules"]),"duplicate rule")
    cache = {}

    def visit(key,stack):
        check(key in known and key not in stack,"cycle or missing evidence")
        if key in cache:
            return cache[key]
        r = known[key]
        src = r["source"]
        if src!=key:
            check(src in known and all(known[src][k]==r[k] for k in ("scope","selector")),
                  "copy changes assertion")
        deps = r["requires"]+([src] if src!=key else [])
        paths = [visit(d,stack|{key}) for d in deps]
        ids = {key} if src==key else set()
        for path in paths:
            ids.update(path or [])
        cache[key] = sorted(ids) if key not in state["withdrawn"] and None not in paths else None
        return cache[key]

    return [(r,visit(k,set())) for k,r in known.items()]


def resolve(state,scope,policy):
    check(policy in POLICIES and scope in DOMAIN,"policy or scope")
    coarse = policy=="C"
    targets = expand(scope[:3]+"*") if coarse else [scope]
    paths = {s:[] for s in targets}
    lost = set()
    for r,ids in evidence(state):
        if policy=="K" and r["event_id"] not in {seed[0] for seed in SEEDS}:
            continue
        for s in targets:
            if s in expand(r["scope"]):
                if ids is None:
                    lost.add(s)
                else:
                    paths[s].append((r["selector"],ids))
    sets = {s:{x for x,_ in rows} for s,rows in paths.items()}
    selectors = set.union(*sets.values())
    pool = POSITION if scope[0]=="P" else [{"U":"T","S":"M","J":"BM"}[scope[0]]]
    hypotheses = [h for h in pool if not selectors or selectors=={h}]
    result = dict(selector=None,hypotheses=hypotheses,paths=[],confirmed=sorted(s for s in sets if sets[s]),
                  votes={s:sorted(v) for s,v in sets.items()},basis="none")
    if any(len(v)>1 for v in sets.values()):
        return dict(result,status="evidence_conflict")
    if len(selectors)>1:
        return dict(result,status="representation_collision")
    if not all(sets.values()):
        if any(s in lost and not sets[s] for s in targets):
            return dict(result,status="withdrawn")
        if policy=="U" and scope[0]=="P" and len(state["baseline"])==1:
            return dict(result,status="unconfirmed_unanimous",selector=state["baseline"][0],
                        hypotheses=state["baseline"],basis="unsupported_hypothesis")
        return dict(result,status="partial_head" if selectors else "unconfirmed")
    alternatives = sorted({tuple(sorted({i for _,ids in combo for i in ids}))
                           for combo in product(*paths.values())})
    # A conjunction containing a complete shorter path adds no independent support.
    minimal = [list(x) for x in alternatives if not any(set(y)<set(x) for y in alternatives)]
    return dict(result,status="confirmed",selector=next(iter(selectors)),
                paths=minimal,basis="confirmed")
