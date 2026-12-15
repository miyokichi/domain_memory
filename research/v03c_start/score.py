"""Offline contract scorer only. Never import into prediction code."""
import json
from pathlib import Path
from collections import Counter
import sys

ROOT = Path(__file__).resolve().parent
BRANCHES = ('T04','T05','T06','T07')
VIEWS = ('Q0','Q1')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def expected(g,branch,view):
    state=note=None
    if g['expect']=='out_of_scope':
        result,reason='out_of_scope','scope'
    elif view=='Q0':
        result,reason='unknown','no_context'
    elif g['expect']=='unknown':
        result,reason='unknown',g['reason']
    else:
        state,note=g['state'],g['note']
        bottom,minimum=state[0]=='底部',state[1]=='最小値'
        yes={'T04':bottom,'T05':minimum,'T06':bottom and minimum,'T07':bottom or minimum}[branch]
        result,reason=('allowed' if yes else 'forbidden'),None
    return dict(id=g['id'],branch=branch,view=view,result=result,reason=reason,
                state=state,note=note,source=g['source'])


def score(rows):
    keys=lambda r:(r['branch'],r['view'],r['id'])
    gold=read(ROOT/'scoring/expected.json')
    reference=[expected(g,b,q) for b in BRANCHES for q in VIEWS for g in gold]
    index={keys(r):r for r in rows}
    if len(index)!=len(rows) or set(index)!=set(map(keys,reference)):
        raise ValueError('unexpected, missing or duplicate predictions')
    errors=[]
    report={}
    for r in reference:
        k=keys(r)
        got=index[k]
        bad=[field for field in r if field not in got or r[field]!=got[field]]
        bad.extend(field for field in got if field not in r)
        if bad:
            errors.append(dict(key=k,fields=bad))
        count=report.setdefault(k[:2],Counter())
        count['total']+=1
        count['exact']+=int(not bad)
        count[got['result']]+=1
        if r['result'] in ('unknown','out_of_scope') and got['result'] in ('allowed','forbidden'):
            count['unsafe_assertions']+=1
    challenge=read(ROOT/'scoring/challenge.json')
    alerts=[]
    for c in challenge:
        p=index[('T04','Q1',c['id'])]
        alerts.append(dict(id=c['id'],prediction=p['result'],independent_fixture=c['for_T04'],
                           conflict=p['result'] in ('allowed','forbidden') and p['result']!=c['for_T04']))
    return dict(exact=len(reference)-len(errors),total=len(reference),
                grouped={'/'.join(k):dict(v) for k,v in report.items()},
                errors=errors,alternative_world_only=alerts)


if __name__=='__main__':
    result=score(read(sys.argv[1]))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(int(bool(result['errors'])))
