"""Run ONLY after sealing. Reference reconstruction, never a model call.
Use without arguments for the three reported formulas. With bundle.json, use real matrices.
"""
from pathlib import Path
import argparse,json,sys
ROOT=Path(__file__).resolve().parents[1]/'v03f3_start'
sys.path.insert(0,str(ROOT))
from lab.engine import read,plan,validate,abstain

def rules(s):
    # Transcribed from report. Not executable text supplied by a model.
    return ['T' not in s or 'B' in s, not s or 'B' in s, s!={'T'}]

def convert(cards):
    return {f'H{n+1:02d}':{i:'include' if rules(set(v))[n] else 'exclude'
                           for i,v in cards.items()} for n in range(3)}

def analyze(bundle=None):
    seed=read(ROOT/'inputs/seed.json')
    probes=read(ROOT/'inputs/probes.json')['cards']
    new=read(ROOT/'inputs/new_cards.json')['cards']
    reviews=read(ROOT/'review/answers.json')
    positive=read(ROOT/'scoring/key.json')['include']
    if bundle is None:
        old=convert({**{r['id']:r['methods'] for r in seed['records']},**probes})
        later=convert(new)
    else:
        old=bundle['old'];later=bundle['new']
    flow=plan(old,seed,probes,reviews)
    if bundle is not None and flow!=bundle['plan']:raise ValueError('plan mismatch')
    validate(later,flow['start'],new)
    result={}
    for w,branch in flow['branches'].items():
        pool=branch['remaining'];asked=[e['q'] for e in branch['log']]
        left=[q for q in probes if q not in asked]
        conflicts={h:[q for q in left if old[h][q] not in ('unsure',reviews[w][q])] for h in pool}
        unknown={h:[q for q in probes if old[h][q]=='unsure'] for h in pool}
        possible=[h for h in pool if not conflicts[h]]
        matched=[h for h in possible if not unknown[h]]
        if not flow['start']:state='no_seed_consistent_candidate'
        elif not pool:state='gap_on_asked'
        elif not possible:state='gap_on_unasked'
        elif not matched:state='insufficient_predictions'
        else:state='covered_on_four_probes'
        def card_score(ids):
            out={k:abstain([later[h][k] for h in ids]) for k in new}
            wrong=[k for k,v in out.items() if v!='hold' and v!=('include' if k in positive[w] else 'exclude')]
            holds=[k for k,v in out.items() if v=='hold']
            return dict(hits=len(new)-len(wrong)-len(holds),total=len(new),errors=sorted(wrong),holds=sorted(holds))
        result[w]=dict(asked=asked,remaining=pool,unasked=left,contradicted_by=conflicts,
              unsure=unknown,fully_matching=matched,diagnosis=state,
              before=card_score(flow['start']),after=card_score(pool))
    return dict(mode='manual_formulas_not_model_predictions' if bundle is None else 'sealed_bundle_matrices',
                old=old,new=later,seed_consistent=flow['start'],branches=result)

if __name__=='__main__':
    arg=argparse.ArgumentParser()
    arg.add_argument('--bundle',type=Path)
    arg.add_argument('--out',type=Path)
    opts=arg.parse_args()
    data=analyze(read(opts.bundle) if opts.bundle else None)
    value=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    if opts.out:
        with opts.out.open('x',encoding='utf8',newline='\n') as f:f.write(value)
    else:print(value,end='')
