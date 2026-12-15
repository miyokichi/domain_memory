"""Post-run structural grading. Never import this module into a model runner."""
from pathlib import Path
import json, hashlib, sys
BASE=Path(__file__).resolve().parent

def require(ok,msg):
    if not ok: raise ValueError(msg)

def unique(pairs):
    require(len(dict(pairs))==len(pairs),'duplicate JSON key')
    return dict(pairs)

def invalid(token):
    raise ValueError('non-finite JSON constant')

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=unique,parse_constant=invalid)

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def index(rows,key):
    require(type(rows) is list,'array required')
    out={}
    for r in rows:
        require(type(r) is dict,'row type')
        k=key(r)
        require(k not in out,'duplicate row')
        out[k]=r
    return out

def nonempty(v):
    return type(v) is str and bool(v.strip())

def cited(row,r,value):
    s=row.get('span')
    if not (type(s) is list and len(s)==3 and type(s[0]) is int and type(s[1]) is int):return False
    i,j,q=s
    return row.get('ref')==r['ref'] and 0<=i<j<=len(r['text']) and r['text'][i:j]==q==value==row.get('value')

def align(defs,source,gold):
    # Match only by cited discovery values, never by order, name or test scores.
    axes={}
    for k,d in defs.items():
        require(nonempty(k),'bad id')
        for field in ['proposed_name','subject','definition','extract_when']:
            require(nonempty(d.get(field)),field)
        for field in ['exclude','vocabulary']:
            a=d.get(field)
            require(type(a) is list and len(a)>=(2 if field=='vocabulary' else 1) and all(map(nonempty,a)) and len(set(a))==len(a),field)
        require(d.get('missing_value_policy')=='unknown','missing policy')
        vals=index(d['values'],lambda r:r['obs'])
        require(vals.keys()<=source.keys(),'foreign discovery record')
        require(all(nonempty(v.get('value')) and cited(v,source[i],v['value']) for i,v in vals.items()),'bad discovery citation')
        require(set(d['vocabulary'])=={v['value'] for v in vals.values()},'not an observed vocabulary')
        for axis in range(2):
            if vals.keys()==source.keys() and all(vals[i]['value']==gold['anchors'][i][axis] for i in source):
                axes.setdefault(axis,[]).append(k)
    return axes

def score(frozen,pred):
    pack=read(frozen)
    results=read(pred)
    gold=read(BASE/'scoring/key.json')
    start=BASE/'discovery/records.json'
    finish=BASE/'transfer/records.json'
    src=index(read(start),lambda x:x['obs'])
    obs=index(read(finish),lambda x:x['obs'])
    require(pack['discovery_sha256']==sha(start) and results['transfer_sha256']==sha(finish),'source mismatch')
    require(results['frozen_sha256']==sha(frozen),'definition mismatch')
    require(results['arm'] in ('brief','full'),'arm')
    require(nonempty(pack['version']),'version')
    defs=index(pack['definitions'],lambda d:d['temporary_id'])
    require(len(defs)<=6,'too many proposals')
    axes=align(defs,src,gold)
    mapped={i:ks[0] for i,ks in axes.items() if len(ks)==1}
    rows=index(results['rows'],lambda r:(r['obs'],r['attribute']))
    require(rows.keys()=={(i,k) for i in obs for k in defs},'row coverage')
    for r in rows.values():
        require(r['status'] in ('known','novel','unknown','error'),'state')
        require(all(x in r for x in ('value','span','ref')),'missing fields')
        if r['status'] in ('unknown','error'):
            require(nonempty(r.get('reason')) and all(r[x] is None for x in ('value','span','ref')),'empty reason or invalid abstention')
        else: require(nonempty(r['value']),'value')
    by={state:[0,0] for state in ('known','novel','unknown')}
    failed=[];hit=unsupported=missing=errors=wrong_value=0
    for i,o in obs.items():
        for axis,v in enumerate(gold['targets'][i]):
            state='unknown' if v is None else 'known' if v in gold['vocab'][axis] else 'novel'
            by[state][1]+=1
            k=mapped.get(axis)
            if k is None:
                missing+=1;why='axis_not_uniquely_anchored'
            else:
                r=rows[i,k]; got=r['status']
                if got=='error': errors+=1;why='error'
                elif got!=state:
                    why='state'
                    if state=='unknown': unsupported+=1
                elif state!='unknown' and not cited(r,o,v):
                    why='value_or_citation';wrong_value+=1
                else:
                    by[state][0]+=1;hit+=1;continue
            failed.append(dict(obs=i,axis=axis,reason=why))
    return dict(arm=results['arm'],proposals=len(defs),anchored=[len(mapped),2],alignment=axes,
                unaligned_or_duplicate_ids=sorted(set(defs)-set(mapped.values())),
                end_to_end=[hit,2*len(obs)],both=[len(obs)-len({r['obs'] for r in failed}),len(obs)],
                conditional=[hit,len(mapped)*len(obs)] if mapped else None,by_expected=by,
                assertions_on_unknown=unsupported,value_or_citation=wrong_value,
                unscorable_due_to_discovery=missing,aligned_errors=errors,
                all_errors=sum(r['status']=='error' for r in rows.values()),failures=failed)

if __name__=='__main__':
    if len(sys.argv)!=3: raise SystemExit('python score.py frozen.json predictions.json')
    print(json.dumps(score(*sys.argv[1:]),ensure_ascii=False,indent=2))
