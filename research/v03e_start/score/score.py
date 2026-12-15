"""Independent fixture checks after predictions have been saved."""
import json,sys
from pathlib import Path

def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def index(rows):
    d={r['id']:r for r in rows}
    if len(d)!=len(rows):
        raise ValueError('duplicate observation')
    return d

def evaluate(data):
    key=load(Path(__file__).parent/'scoring/expected.json')
    if key['sha256']!=data['sha256']: raise ValueError('wrong source digest')
    ref,actual=index(key['rows']),index(data['rows'])
    if ref.keys()!=actual.keys(): raise ValueError('missing or extra observation')
    full=data['mode']!='links_only'
    counts={'linked': [0,8],'hold':[0,4]}
    if full: counts.update(attributes=[0,16],complete_pairs=[0,8],known=[0,12],novel=[0,2],unknown=[0,2])
    errors={}
    for oid,r in ref.items():
        got=actual[oid]
        bad=[k for k in r if k!='features' and (k not in got or r[k]!=got[k])]
        if any(k in got for k in ('eligibility','selected','decision','approved')):
            bad.append('scope_violation')
        linked=r['status']=='linked'
        if not linked and 'features' in got: bad.append('unlinked_features')
        counts['linked' if linked else 'hold'][0]+=int(not bad)
        if full and linked:
            anchor_ok=not bad
            for k,v in r['features'].items():
                y=got.get('features',{}).get(k)
                ok=anchor_ok and y==v and (v[2] is None or type(y[2]) is int)
                counts['attributes'][0]+=int(ok)
                counts[v[0]][0]+=int(ok)
                if not ok: bad.append(k)
            counts['complete_pairs'][0]+=int(not bad)
        if bad: errors[oid]=bad
    return dict(mode=data['mode'],matched_total=counts,errors=errors)

if __name__=='__main__':
    report=evaluate(load(sys.argv[1]))
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(int(bool(report['errors'])))
