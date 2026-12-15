"""Deterministic control only. Never interprets free text."""
import json
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
def unique(pairs):
    if len(dict(pairs))!=len(pairs): raise ValueError('duplicate key')
    return dict(pairs)
def invalid(t):raise ValueError('invalid '+t)
def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'),object_pairs_hook=unique,parse_constant=invalid)
def check(t,msg):
    if not t:raise ValueError(msg)
def abstain(vals):
    s=set(vals)
    return next(iter(s)) if s in ({'include'},{'exclude'}) else 'hold'
def select(pool,old,qs,asked):
    ranks=[]
    for q in qs:
        if q in asked: continue
        votes=[old[h][q] for h in pool]
        gain=votes.count('include')*votes.count('exclude')
        if gain:ranks.append((-gain,q))
    return min(ranks)[1] if ranks else None
def apply(pool,old,q,a):
    check(a in ('include','exclude'),'review')
    return [h for h in pool if old[h][q] in (a,'unsure')]
def validate(matrix,ids,cards):
    check(type(matrix) is dict and set(matrix)==set(ids),'hypotheses')
    for row in matrix.values():
        check(type(row) is dict and set(row)==set(cards),'cards')
        check(all(x in ('include','exclude','unsure') for x in row.values()),'vote')
def plan(old,seed,probes,worlds):
    targets={r['id']:r['answer'] for r in seed['records']}
    validate(old,old,[*targets,*probes])
    start=sorted(h for h,r in old.items() if all(r[q]==a for q,a in targets.items()))
    runs={}
    for w,answers in worlds.items():
        pool=start[:];log=[]
        for _ in range(2):
            q=select(pool,old,probes,{e['q'] for e in log})
            if not q:break
            a=answers[q];pool=apply(pool,old,q,a)
            log.append(dict(q=q,answer=a,remaining=pool))
        runs[w]=dict(log=log,remaining=pool)
    return dict(start=start,branches=runs)
