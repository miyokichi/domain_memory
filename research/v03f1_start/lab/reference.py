"""Offline structural examples only. Does not decide what any sentence means."""
from pathlib import Path
import json,sys

def check(ok):
    if not ok:raise ValueError('invalid')
def unique(items):
    check(len(items)==len(dict(items)))
    return dict(items)
def invalid(token):raise ValueError('constant')
def text(v):return type(v) is str and bool(v.strip())

def validate(r,source,vocab,policy):
    check({'ref','value','status'}<=r.keys())
    state=r['status']
    check(state in ('known','novel','unknown'))
    if state=='unknown':
        check(text(r.get('reason')) and r['value'] is None and r['ref'] is None and 'quote_start' not in r)
        return state
    if 'reason' not in r:
        check(policy in 'CD')
    else:
        check(text(r['reason']) or (policy in 'BCD' and r['reason'] is None))
    value=r['value']
    check(text(value) and r['ref']==source['ref'])
    check((value in vocab)==(state=='known'))
    s=source['text']
    if 'quote_start' in r:
        i=r['quote_start']
        check(type(i) is int and i>=0 and s[i:i+len(value)]==value)
    else:
        check(s.find(value)>=0 and s.find(value)==s.rfind(value))
    return state

def classify(c,defs,p):
    fail=['error']*len(defs)
    try:
        obj=json.loads(c['raw'],object_pairs_hook=unique,parse_constant=invalid)
        check(type(obj) is dict and set(obj)=={'rows'})
        rows=obj['rows']; src=c['source']
        check(type(rows) is list and len(rows)==len(defs))
        check(all(type(r) is dict and r.get('obs')==src['obs'] and text(r.get('attribute')) for r in rows))
        by_id={r['attribute']:r for r in rows}
        check(set(by_id)=={d['temporary_id'] for d in defs})
    except (ValueError,TypeError,KeyError): return fail
    out=[]
    for d in defs:
        try: out.append(validate(by_id[d['temporary_id']],src,d['vocabulary'],p))
        except (ValueError,TypeError,KeyError):
            if p!='D':return fail
            out.append('error')
    return out

def run():
    x=json.loads((Path(__file__).resolve().parents[1]/'inputs/contracts.json').read_text(encoding='utf8'))
    return {c['id']:{p:classify(c,x['definitions'],p) for p in 'ABCD'} for c in x['cases']}

if __name__=='__main__':
    with open(sys.argv[1],'x',encoding='utf8') as f:json.dump(run(),f,indent=2)
