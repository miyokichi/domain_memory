"""Compare only structural statuses. Not the original 3F transfer scorer."""
import json,sys
from pathlib import Path

def unique(pairs):
    if len(dict(pairs))!=len(pairs):raise ValueError('duplicate key')
    return dict(pairs)

def grade(result):
    gold=json.loads((Path(__file__).resolve().parent/'scoring/expected.json').read_text(encoding='utf8'),object_pairs_hook=unique)
    if type(result) is not dict or gold.keys()!=result.keys():raise ValueError('coverage')
    bad={}
    for k,v in gold.items():
        if type(result[k]) is not dict or result[k].keys()!=v.keys():raise ValueError('policies')
        for p,pair in v.items():
            if result[k][p]!=pair:bad.setdefault(k,[]).append(p)
    return dict(matched=len(gold)-len(bad),total=len(gold),failed=bad)

if __name__=='__main__':
    report=grade(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'),object_pairs_hook=unique))
    print(json.dumps(report,indent=2))
    raise SystemExit(int(bool(report['failed'])))
