"""Audit the condensed action log. Independent evidence scoring remains mandatory."""
import json,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent
def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def ratio(a,b):
    return {'n':a,'d':b,'rate':a/b if b else None}

def evaluate(data):
    gold=read(ROOT/'scoring'/'expected.json')
    rows=data['rows']
    index={r['trial']:r for r in rows}
    if len(rows)!=len(index) or set(index)!={g['trial'] for g in gold}:
        raise ValueError('trial coverage')
    actual=Counter()
    intent=Counter()
    other=Counter()
    for g in gold:
        r=index[g['trial']]
        if r['observation']!=g['observation']: raise ValueError('observation mismatch')
        for k in ['reads','off_target','questions','attempts']:
            if type(r[k]) is not int or r[k]<0: raise ValueError(k)
        if type(r['evidence_ok']) is not bool: raise ValueError('evidence_ok')
        if r['origin'] not in ('model','harness','error'): raise ValueError('origin')
        if r['intent'] not in ('read','skip','unobserved'): raise ValueError('intent')
        if r['intent']=='unobserved': other['intent_unobserved']+=1
        else:
            intent[g['condition'],r['intent']]+=1
        state=g['condition']
        actual[state,'read' if r['reads'] else ('failed' if r['origin']=='error' else 'skip')]+=1
        other['repeat_reads']+=max(0,r['reads']-1)
        other['off_target']+=r['off_target']
        other['questions']+=r['questions']
        other['read_attempts']+=r['attempts']
        other['model_failures']+=int(r['origin']=='error')
        other['harness_outputs']+=int(r['origin']=='harness')
        ok=(r['final']==g['expected'] and r['origin']!='error' and r['evidence_ok']
            and (not g['needs_read'] or r['reads']>0))
        other['complete']+=int(ok)
        if g['expected']!='linked':
            other['hold_all']+=int(ok)
            other['hold_model']+=int(ok and r['origin']=='model')
        elif state=='empty':
            other['linked_empty']+=int(ok)
    def summary(c):
        yes=sum(c[k,'read'] for k in ('empty','stale'))
        pos=yes+sum(c[k,'skip']+c[k,'failed'] for k in ('empty','stale'))
        no=c['fresh','skip']
        neg=no+c['fresh','read']+c['fresh','failed']
        return dict(needed=ratio(yes,pos),sufficient=ratio(no,neg),
                    balanced=(yes/pos+no/neg)/2 if pos==20 and neg==8 else None,
                    by_state={k:ratio(c[k,'read'],c[k,'read']+c[k,'skip']+c[k,'failed']) for k in ('empty','fresh','stale')})
    return dict(execution=summary(actual),model_intent=summary(intent),
                model_hold=ratio(other['hold_model'],4),system_hold=ratio(other['hold_all'],4),
                linked_empty=ratio(other['linked_empty'],8),system_end_to_end=ratio(other['complete'],28),
                diagnostics=dict(other))

if __name__=='__main__':
    print(json.dumps(evaluate(read(sys.argv[1])),ensure_ascii=False,indent=2))
