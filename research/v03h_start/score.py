"""Post-seal scorer. This module and the reference interpreter stay outside generation."""
import json,sys
from lab.rules import BASE,read,check,validate,prune,consensus
def load(f):return read(BASE/f)
def pools(w,exprs):
    a=load('inputs/initial.json')
    known=load('review/history.json')[w]
    extra=load('review/extra.json')
    pairs=[(r['methods'],r['answer']) for r in a['seed']]
    called=a['challenge3'][w]
    pairs.extend((a['probes'][q],known[q]) for q in called)
    raw=prune(exprs,pairs)
    old=prune(raw,[(ms,known[q]) for q,ms in a['probes'].items() if q not in called])
    cross=old if w=='L7' else prune(old,[(extra['cards'][k],ans) for k,ans in zip(['r1','r2','r3','r4'],extra['answers'][w])])
    return dict(fit=raw,verified=old,extended=cross)
def calc(got,truth):
    correct=wrong=held=0
    for k,y in truth.items():
        x=got[k]
        if x=='hold':held+=1
        elif x==y:correct+=1
        else:wrong+=1
    n=correct+wrong
    return dict(correct=correct,wrong=wrong,hold=held,coverage=[n,len(truth)],precision=[correct,n] if n else None)
def score(data):
    key=load('scoring/key.json')
    cards=load('final/cards.json');cases=load('final/cases.json')['cases']
    check(set(data)=={'L7/control','M4/minus','M4/full','N9/minus','N9/full'},'arms')
    results={}
    for arm,d in sorted(data.items()):
        w=arm.split('/')[0]
        if set(d)=={'error'}:
            check(w!='L7' and type(d['error']) is str and d['error'].strip(),'invalid failure')
            results[arm]=dict(error=d['error'],metrics=None)
            continue
        check(set(d)=={'expressions','stages'},'fields')
        ex=d['expressions']
        check(type(ex) is list and len(ex)<=4,'count')
        for e in ex:validate(e)
        if w=='L7':check(ex==[['any',['size','eq',0],['has','B']]],'L7 protected')
        px=pools(w,ex)
        check(d['stages'].keys()==px.keys(),'stages')
        detail={}
        for s,candidates in px.items():
            row=d['stages'][s]
            check(set(row)=={'legacy','fresh','decisions'},'stage keys')
            out={'survivors':len(candidates)}
            for batch in ('legacy','fresh'):
                expected={k:consensus(candidates,ms) for k,ms in cards[batch].items()}
                check(row[batch]==expected,arm+' '+s+' '+batch+' vote mismatch')
                out[batch]=calc(row[batch],key['truth'][w][batch])
            out['fresh_groups']={}
            for group in ('same_as_E','same_as_G','two_new'):
                part={k:key['truth'][w]['fresh'][k] for k,ms in cards['fresh'].items()
                      if ('two_new' if 'G' in ms else 'same_as_E' if len(ms)<=2 else 'same_as_G')==group}
                out['fresh_groups'][group]=calc(row['fresh'],part)
            preds=row['decisions']
            check(preds.keys()==key['numeric'].keys(),'cases')
            counts=dict(right_numeric=0,false_numeric=0,missed_numeric=0,right_hold=0)
            exact=[];bad=[]
            for c in cases:
                i=c['id'];y=key['numeric'][i];val=preds[i];k=c['card']
                expected=y if row['legacy'][k]=='include' else None
                check(val==expected,arm+' '+s+' '+i+' decision mismatch')
                target=y if key['truth'][w]['legacy'][k]=='include' else None
                if val is not None and val==target:counts['right_numeric']+=1;exact.append(i)
                elif val is not None:counts['false_numeric']+=1;bad.append(i)
                elif target:counts['missed_numeric']+=1
                else:counts['right_hold']+=1
            out.update(numeric=counts,correct_ids=exact,false_ids=bad)
            detail[s]=out
        results[arm]=detail
    return results

if __name__=='__main__':
    print(json.dumps(score(read(sys.argv[1])),ensure_ascii=False,indent=2))
