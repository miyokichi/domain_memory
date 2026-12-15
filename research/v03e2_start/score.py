import json,sys
from pathlib import Path

def no_duplicates(items):
    if len(dict(items))!=len(items): raise ValueError('duplicate record')
    return dict(items)

def score(path):
    gold=json.loads((Path(__file__).parent/'scoring/expected.json').read_text(encoding='utf8'))
    pred=json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=no_duplicates)
    if not isinstance(pred,dict) or pred.keys()!=gold.keys(): raise ValueError('coverage')
    result={}
    for prefix in ('K','V'):
        ids=[i for i in gold if i.startswith(prefix)]
        failed=[i for i in ids if pred[i]!=gold[i]]
        result[prefix]=dict(matched=len(ids)-len(failed),total=len(ids),failed=failed)
    return result

if __name__=='__main__':
    report=score(sys.argv[1])
    print(json.dumps(report,indent=2))
    raise SystemExit(int(any(r['failed'] for r in report.values())))
