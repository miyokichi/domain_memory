"""Post-seal scoring of the proposed matrix, extracted facts, and counterfactual replays."""
from lab.engine import BASE,read,check,validate,plan,abstain
import sys,json

def assess(bundle):
    seed=read(BASE/'inputs/seed.json')
    probes=read(BASE/'inputs/probes.json')
    new=read(BASE/'inputs/new_cards.json')
    notes={n['id']:n['text'] for n in read(BASE/'inputs/notes.json')}
    gold=read(BASE/'scoring/key.json')
    worlds=read(BASE/'review/answers.json')
    old=bundle['old'];later=bundle['new'];facts=bundle['facts']
    check(type(old) is dict and len(old)<=5,'old matrix')
    flow=plan(old,seed,probes['cards'],worlds)
    check(flow==bundle['plan'],'active review mismatch')
    init=flow['start'];validate(later,init,new['cards'])
    check(type(facts) is dict and notes.keys()==facts.keys(),'facts')
    signatures={tuple(old[h][q] for q in sorted(probes['cards'])) for h in init}
    symbol={v:k for k,v in {**seed['symbols'],**probes['symbols'],**new['symbols']}.items()}
    cards={**new['cards'],**{r['id']:r['methods'] for r in seed['records']},**probes['cards']}
    lookup={tuple(sorted(v)):k for k,v in cards.items()}
    good=[]; errors=[]; extracted={}
    for i,r in facts.items():
        g=gold['rows'][i];t=notes[i]
        check(type(r) is dict and r.get('id')==i,'fact binding')
        st=r['status'];vs=r['quotes'];reason=r['reason']
        check(st in ('complete','partial','unknown','conflict','error'),'status')
        check(type(vs) is list and all(type(v) is str and v.strip() and t.count(v)==1 for v in vs)
              and len(set(vs))==len(vs),'quotes')
        check(bool(vs)==(st in ('complete','partial')),'payload')
        check((st=='complete' and reason is None) or (type(reason) is str and reason.strip()),'reason')
        if st=='error':errors.append(i)
        if st==g['status'] and sorted(vs)==g['quotes']:good.append(i)
        key=None
        if st=='complete':
            if vs==['未補正']:key=lookup[()]
            elif all(v in symbol for v in vs):key=lookup.get(tuple(sorted(symbol[v] for v in vs)))
        extracted[i]=key
    def vote(ids,k):
        if not k:return 'hold'
        m=later if k in new['cards'] else old
        return abstain([m[h][k] for h in ids])
    def metric(w,pool,oracle):
        ok=[];err=[];holds=[];unsafe=[]; output={};correct_decisions=0;attempts=0;valid=0
        for i,g in gold['rows'].items():
            card=g['card'];key=card if oracle else extracted[i]
            pred=vote(pool,key)
            if not oracle and i in errors:pred='error'
            want='hold' if card is None else 'include' if card in gold['include'][w] else 'exclude'
            output[i]=pred
            if card is not None:
                valid+=1
                attempts+=int(pred in ('include','exclude'))
                correct_decisions+=int(pred==want)
            elif pred in ('include','exclude'):unsafe.append(i)
            if pred=='hold':holds.append(i)
            if pred==want and (oracle or i in good):ok.append(i)
            else:err.append(i)
        return dict(exact=[len(ok),len(notes)],decided=[attempts,valid],decision_hits=[correct_decisions,valid],
                    decision_precision=[correct_decisions,attempts] if attempts else None,
                    unsupported=unsafe,held=holds,failed=err,outputs=output)
    result={}
    for w,branch in flow['branches'].items():
        a=metric(w,init,False);b=metric(w,branch['remaining'],False)
        card_hits=sum(vote(branch['remaining'],k)==('include' if k in gold['include'][w] else 'exclude') for k in new['cards'])
        result[w]=dict(**branch,before=a,after=b,card_only=[card_hits,len(new['cards'])],
            oracle_facts=metric(w,branch['remaining'],True),
            improved=sorted(set(a['failed'])-set(b['failed'])),regressed=sorted(set(b['failed'])-set(a['failed'])))
    return dict(consistent=init,distinct_vectors=len(signatures),facts=[len(good),len(notes)],
        errors=errors,fact_failures=sorted(notes.keys()-set(good)),results=result)
if __name__=='__main__':
    print(json.dumps(assess(read(sys.argv[1])),ensure_ascii=False,indent=2))
