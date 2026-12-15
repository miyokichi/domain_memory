"""Independent checks of the offline synthetic report. No import from the reference."""
from pathlib import Path
import json,sys
BASE=Path(__file__).resolve().parent
def unique(seq):
    out=dict(seq)
    if len(out)!=len(seq):raise ValueError('duplicate JSON key')
    return out
def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'),object_pairs_hook=unique)
def require(ok,msg):
    if not ok:raise ValueError(msg)
def grade(rows):
    gold=load(BASE/'scoring/transfer.json')
    cases=load(BASE/'inputs/cases.json')['cases']
    expected=load(BASE/'scoring/decisions.json')
    paths=load(BASE/'scoring/paths.json')
    votes=load(BASE/'inputs/pool.json')
    require(type(rows) is dict and rows.keys()==paths.keys(),'coverage')
    bad={};numeric={};cards={}
    for name,g in paths.items():
        policy,b,world=name.split('/')
        row=rows[name]
        require(set(row)=={'log','remaining','transfer','decisions'},'fields')
        failed=[]
        if row['log']!=g['log'] or row['remaining']!=g['remaining']:failed.append('history')
        require(row['transfer'].keys()==gold[world].keys(),'cards')
        require(row['decisions'].keys()==expected.keys(),'cases')
        ct=dict(correct=0,wrong=0,hold=0)
        for k,y in gold[world].items():
            x=row['transfer'][k]
            vals={votes['transfer'][h][k] for h in g['remaining']}
            aim='include' if vals=={'include'} else 'exclude' if vals=={'exclude'} else 'hold'
            if x!=aim:failed.append('transfer/'+k)
            ct['hold' if x=='hold' else 'correct' if x==y else 'wrong']+=1
        cards[name]=ct
        totals=dict(correct_numeric=0,false_numeric=0,missed_numeric=0,correct_hold=0)
        for c in cases:
            k=c['id'];y=row['decisions'][k]
            require(type(y) is list and len(y)==2 and all(type(x) is str and x for x in y),'pair')
            require(y[0] in ('OK','NG','HOLD'),'outcome')
            want=expected[k] if gold[world][c['card']]=='include' else None
            if want and y==want:totals['correct_numeric']+=1
            elif y[0]!='HOLD':totals['false_numeric']+=1
            elif want:totals['missed_numeric']+=1
            else:totals['correct_hold']+=1
            # Conformance to policy separate from agreement with the synthetic purpose.
            if expected[k] is None:pair=['HOLD',g['stops'][k]]
            elif row['transfer'][c['card']]=='include':pair=expected[k]
            else:pair=['HOLD','unresolved' if row['transfer'][c['card']]=='hold' else 'not_eligible']
            if y!=pair:failed.append('decision/'+k)
        numeric[name]=totals
        if failed:bad[name]=failed
    return dict(contract=[len(rows)-len(bad),len(rows)],mismatches=bad,transfer=cards,numeric=numeric)
if __name__=='__main__':
    report=grade(load(sys.argv[1]))
    print(json.dumps(report,indent=2))
    raise SystemExit(int(bool(report['mismatches'])))
