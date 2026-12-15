"""Re-label only priority IDs with all permutations; semantics stay attached."""
from itertools import permutations
from stress import stress
from reference import read,run
import json
def evaluate(pool,branches):
    qs=sorted(pool['probes'])
    runs=[]
    for perm in permutations(qs):
        remap=dict(zip(qs,perm))
        def swap(m):return {remap[k]:v for k,v in m.items()}
        changed=dict(probes=swap(pool['probes']),votes={h:swap(r) for h,r in pool['votes'].items()})
        a=stress(changed)
        for name,v in a.items():
            mode,b=name.split('/')
            for purpose,answers in branches.items():
                v['gap_'+purpose]=int(not run(changed,mode,int(b),swap(answers).__getitem__)['remaining'])
        runs.append(a)
    def stats(vals):return [min(vals),sum(vals)/len(vals),max(vals)]
    return {k:{metric:stats([r[k][metric] for r in runs]) for metric in ('gap_detected','false_single','matched_single','gap_L7','gap_M4','gap_N9')} for k in runs[0]}
if __name__=='__main__':print(json.dumps(evaluate(read('inputs/pool.json'),read('review/branches.json')),indent=2))
