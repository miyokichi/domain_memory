"""Compare a sealed matrix of classifications only. No extraction or semantic scoring."""
from pathlib import Path
import json,sys

def unique(pairs):
    if len(dict(pairs))!=len(pairs):raise ValueError('duplicate key')
    return dict(pairs)

def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=unique)

def grade(pred):
    gold=read(Path(__file__).parent/'scoring'/'expected.json')
    if type(pred) is not dict or pred.keys()!=gold.keys():raise ValueError('scenario coverage')
    errors={}; hits=total=0
    for k,g in gold.items():
        p=pred[k]
        if type(p) is not dict or p.keys()!=g.keys():raise ValueError('columns '+k)
        if type(p['states']) is not dict or p['states'].keys()!=g['states'].keys():raise ValueError('facts '+k)
        wrong=[f for f in g if f!='states' and p[f]!=g[f]]
        missing=[i for i,v in g['states'].items() if p['states'][i]!=v]
        total+=len(g['states']); hits+=len(g['states'])-len(missing)
        if wrong or missing:errors[k]=dict(fields=wrong,facts=missing)
    return dict(exact_scenarios=[len(gold)-len(errors),len(gold)],state_cells=[hits,total],failures=errors)

if __name__=='__main__':
    result=grade(read(sys.argv[1]))
    print(json.dumps(result,indent=2))
    raise SystemExit(int(bool(result['failures'])))
