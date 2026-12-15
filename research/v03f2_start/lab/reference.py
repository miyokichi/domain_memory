"""Concept boundary lab. Only pre-structured, synthetic inputs. No LLM or gold access."""
from pathlib import Path
from itertools import product
import sys,json
BASE=Path(__file__).resolve().parents[1]/'inputs'

def read(name):
    return json.loads((BASE/name).read_text(encoding='utf8'))

def ok(cond):
    if not cond:raise ValueError("invalid fixture")

def active(sc,questions):
    history={};current={}
    for e in sc['events']:
        key=e['id']
        if key in history:
            ok(history[key]==e)
            continue
        history[key]=e
        if e['scope']!=sc['scope']: continue
        if e['kind']=='retract':
            ok(e['target'] in current)
            del current[e['target']]
        else:
            ok(e['kind']=='review' and e['q'] in questions)
            ok(e['answer'] in ('include','exclude','unknown','conditional'))
            ok(all(type(e[k]) is str and e[k].strip() for k in ['ref','quote','reviewer','id']))
            current[key]=e
    labels={}
    for e in current.values():
        if e['answer'] in ('include','exclude'):
            labels.setdefault(questions[e['q']]['probe'],set()).add(e['answer']=='include')
    return labels

def fact_state(f,models,spec):
    if not models:return 'blocked'
    for i,j,t in f['spans']:
        ok(type(i) is int and type(j) is int and 0<=i<j<=len(f['text']) and f['text'][i:j]==t)
    if f['relation']=='conflict':return 'source_conflict'
    if f['relation']!='direct':return 'unknown'
    if f['probe']=='base':
        ok(len(f['spans'])==1 and f['spans'][0][2] in spec['axes'][f['axis']]['old'])
        return 'known'
    votes={v.get(f['probe']) for v in models.values()}
    if votes=={True}:return 'novel_candidate'
    if votes=={False}:return 'out_of_scope'
    return 'boundary_pending'

def solve(spec,facts,sc):
    qs=spec['questions']
    a,b=[spec['axes'][k]['profiles'] for k in ['T','C']]
    models={i+j:{**a[i],**b[j]} for i,j in product(a,b)}
    try:labels=active(sc,qs)
    except (ValueError,KeyError,TypeError):
        status='invalid_evidence';models={}
    else:
        if any(len(v)>1 for v in labels.values()):
            status='evidence_conflict';models={}
        else:
            models={k:m for k,m in models.items() if all(m[p] in vals for p,vals in labels.items())}
            status='hypothesis_gap' if not models else 'candidate_only' if len(models)==1 else 'investigating'
    ranks=[]
    for k,q in qs.items():
        yes=sum(m[q['probe']] for m in models.values())
        gain=yes*(len(models)-yes)
        if gain:ranks.append((-gain,k))
    return dict(status=status,remaining=sorted(models),next_question=min(ranks)[1] if ranks else None,
                states={f['id']:fact_state(f,models,spec) for f in facts})

def run():
    spec=read('model.json');facts=read('facts.json')
    return {s['id']:solve(spec,facts,s) for s in read('scenarios.json')}

if __name__=='__main__':
    with open(sys.argv[1],'x',encoding='utf8') as out:json.dump(run(),out,indent=2)
