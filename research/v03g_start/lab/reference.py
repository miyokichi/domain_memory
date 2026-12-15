"""Offline synthetic control. Pure finite search plus a separate sandboxed decision rule."""
from pathlib import Path
from decimal import Decimal, InvalidOperation
import json,sys
BASE=Path(__file__).resolve().parents[1]
def read(name):return json.loads((BASE/name).read_text(encoding='utf8'))
def split(votes,ids,q):
    x=[votes[h][q] for h in ids]
    return x.count('include')*x.count('exclude')
def pick(pool,ids,used,policy,limit=4):
    votes=pool['votes'];qs=pool['probes']
    left=set(qs)-set(used)
    if not left or not ids:return None
    if policy=='reserve' and used and len(used)+1==limit and len(ids)>1:
        shared=[k for k in left if len({v[k] for v in votes.values()})==1 and next(iter(votes.values()))[k]!='unsure']
        if shared:return min(shared,key=lambda k:(len(qs[k]),k))
    rank=lambda q:(-split(votes,ids,q),q)
    q=min(left,key=rank)
    if split(votes,ids,q):return q
    if policy=='split':return None
    # Falsification: previously contested first, then shortest unanimous example.
    certain=[k for k in left if all(votes[h][k]!='unsure' for h in ids)]
    if not certain:return None
    return min(certain,key=lambda k:(-split(votes,list(votes),k),len(qs[k]),k))
def run(pool,policy,limit,ask):
    ids=sorted(pool['votes']);used=[];log=[]
    for _ in range(limit):
        q=pick(pool,ids,used,policy,limit)
        if q is None:break
        prior=split(pool['votes'],ids,q)
        kind='split' if prior else ('challenge' if split(pool['votes'],pool['votes'],q) else 'shared')
        val=ask(q)
        if val not in ('include','exclude'):raise ValueError('binary synthetic answers only')
        used.append(q)
        ids=[h for h in ids if pool['votes'][h][q] in (val,'unsure')]
        log.append(dict(q=q,kind=kind,answer=val,remaining=ids))
    return dict(log=log,remaining=ids)
def consensus(pool,ids,card):
    vals={pool['transfer'][h][card] for h in ids}
    return next(iter(vals)) if vals in ({'include'},{'exclude'}) else 'hold'
def decide(rule,c,vote):
    def stop(reason):return ['HOLD',reason]
    if c['bridge']!=rule['bridge'] or not rule['bridge']:return stop('no_bridge')
    if c['scope']!=rule['scope'] or c['revision']!=rule['revision']:return stop('scope')
    if c['current'] is not True:return stop('stale')
    if c['fact']!='complete':return stop(c['fact'])
    if c['kind']!='measured' or not c['ref']:return stop('source')
    if c['unique'] is not True:return stop('selection_missing')
    if c['unit'] not in ('nm','µm'):return stop('unit')
    try:v=Decimal(c['value'])
    except (ValueError,TypeError,InvalidOperation):return stop('value')
    if not v.is_finite() or v<0:return stop('value')
    if vote!='include':return stop('not_eligible' if vote=='exclude' else 'unresolved')
    diff=v*(1000 if c['unit']=='µm' else 1)-Decimal(rule['minimum_nm'])
    return ['OK' if diff>=0 else 'NG','0' if diff==0 else format(diff.normalize(),'f')]
def main():
    pool=read('inputs/pool.json');branches=read('review/branches.json');cases=read('inputs/cases.json')
    out={}
    for policy in ['split','challenge','reserve']:
        for b in range(5):
            for key,answers in branches.items():
                row=run(pool,policy,b,answers.__getitem__)
                row['transfer']={c:consensus(pool,row['remaining'],c) for c in sorted(next(iter(pool['transfer'].values())))}
                row['decisions']={c['id']:decide(cases['rule'],c,row['transfer'][c['card']]) for c in cases['cases']}
                out[f'{policy}/{b}/{key}']=row
    return out
if __name__=='__main__':
    with open(sys.argv[1],'x',encoding='utf8') as f:json.dump(main(),f,indent=2)
