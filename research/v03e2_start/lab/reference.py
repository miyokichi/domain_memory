"""Test-only decision examples. No model calls or production validators."""
import json
from pathlib import Path
import sys

BASE=Path(__file__).resolve().parents[1]/'inputs'

def load(n):
    return json.loads((BASE/n).read_text(encoding='utf8'))

def unique(items):
    out={}
    for k,v in items:
        if k in out: raise ValueError('duplicate')
        out[k]=v
    return out

def reject(s):
    raise ValueError('invalid constant')

def normalize(raw,definitions):
    # Real implementation must validate frozen definition, version and hash first.
    obj=json.loads(raw,object_pairs_hook=unique,parse_constant=reject)
    if type(obj) is not dict: raise ValueError('root')
    ids=[d['temporary_id'] for d in definitions]
    names=[d['proposed_name'] for d in definitions]
    if not ids or not all(type(k) is str and k.strip() for k in ids) or len(set(ids))!=len(ids):
        raise ValueError('invalid IDs')
    if set(obj)==set(ids): return 'canonical',obj
    if not all(type(k) is str and k.strip() for k in names) or len(set(names))!=len(ids) or set(names)&set(ids):
        raise ValueError('unsafe names')
    if set(obj)!=set(names): raise ValueError('unapproved keys')
    mapping=dict(zip(names,ids))
    return 'exact_name',{mapping[k]:v for k,v in obj.items()}

def compare(before,now):
    # Inputs represent the result after explicit current-source lookup.
    if now['link']=='io_error': return 'error'
    if any(before[k]!=now[k] for k in ('obs','target','scope','definition_sha256')):
        return 'blocked'
    if now['link'] in ('not_found','conflict','missing_key','revision_mismatch'):
        return 'hold'
    if now['link']!='linked' or not now['text'] or not now['note']: return 'blocked'
    return 'revalidate' if all(before[k]==now[k] for k in ('key','link','note','text')) else 'reextract'

def run():
    defs=load('definitions.json')['definitions']
    out={}
    for row in load('keys.json'):
        try: out[row['case']]=normalize(row['raw'],defs)[0]
        except ValueError: out[row['case']]='reject'
    for row in load('revisions.json'):
        out[row['case']]=compare(row['before'],row['current'])
    return out

if __name__=='__main__':
    with Path(sys.argv[1]).open('x',encoding='utf8') as f:
        json.dump(run(),f,indent=2)
