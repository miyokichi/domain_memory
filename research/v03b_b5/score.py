"""Offline scorer. No dependency on the reference implementation."""
import sys
import json
from pathlib import Path

def index(path):
    rows = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    out = {r['case']:r for r in rows}
    if len(rows) != len(out):
        raise ValueError('duplicate case')
    return out

def score(path):
    gold = index(Path(__file__).parent/'scoring'/'expected.json')
    got = index(path)
    if set(got)!=set(gold):
        raise ValueError('missing or extra case')
    errors = {}
    for k,row in gold.items():
        mismatched = [f for f,v in row.items() if type(got[k].get(f)) is not type(v) or got[k][f]!=v]
        if mismatched:
            errors[k] = mismatched
    return dict(correct=len(gold)-len(errors),total=len(gold),errors=errors)

if __name__=='__main__':
    result=score(sys.argv[1])
    print(json.dumps(result,indent=2))
    raise SystemExit(int(bool(result['errors'])))
