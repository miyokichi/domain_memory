"""Test-only interpreter for a bounded set expression. Never runs generated code."""
import json
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
def unique(items):
    if len(items)!=len(dict(items)):raise ValueError('duplicate')
    return dict(items)
def reject(x):raise ValueError(x)
def read(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'),object_pairs_hook=unique,parse_constant=reject)
def check(ok,msg):
    if not ok:raise ValueError(msg)
def validate(expr,allowed=('B','T','D')):
    left=31
    def walk(x,depth):
        nonlocal left
        left-=1
        check(left>=0 and depth<=6,'bounds')
        check(type(x) is list and len(x)>=2 and type(x[0]) is str,'expr')
        op=x[0]
        if op=='has':
            check(len(x)==2 and type(x[1]) is str and x[1] in allowed,'symbol')
        elif op=='size':
            check(len(x)==3 and x[1] in ('eq','le','ge') and type(x[2]) is int and 0<=x[2]<=6,'size')
        else:
            check((op=='not' and len(x)==2) or (op in ('all','any') and 3<=len(x)<=7),'operator')
            for child in x[1:]:walk(child,depth+1)
    walk(expr,1)
def vote(expr,methods,allowed=('B','T','D')):
    validate(expr,allowed)
    check(type(methods) is list and all(type(v) is str and v for v in methods) and len(set(methods))==len(methods),'methods')
    def go(x):
        op=x[0]
        if op=='has':return x[1] in methods
        if op=='size':
            n=len(methods)
            return {'eq':n==x[2],'le':n<=x[2],'ge':n>=x[2]}[x[1]]
        if op=='not':return not go(x[1])
        return (all if op=='all' else any)(go(c) for c in x[1:])
    return 'include' if go(expr) else 'exclude'
def consensus(pool,ms):
    s={vote(e,ms) for e in pool}
    return next(iter(s)) if len(s)==1 else 'hold'
def prune(pool,pairs):
    return [e for e in pool if all(vote(e,x)==a for x,a in pairs)]
