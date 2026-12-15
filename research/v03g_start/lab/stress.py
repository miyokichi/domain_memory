"""Exhaustive 2^4 table test. Not an estimate of field frequency."""
from reference import read,run
from itertools import product
import json
def stress(pool):
    qs=sorted(pool['probes'])
    out={}
    for pol in ['split','challenge','reserve']:
        for b in range(5):
            agg=dict(gap_detected=0,gap_total=0,false_single=0,missed_unresolved=0,matched_single=0,false_gap=0,asked=0)
            for pattern in product(['include','exclude'],repeat=len(qs)):
                world=dict(zip(qs,pattern))
                matches=[h for h,v in pool['votes'].items() if v==world]
                r=run(pool,pol,b,world.__getitem__)
                agg['asked']+=len(r['log'])
                n=len(r['remaining'])
                agg['gap_total']+=not matches
                agg['gap_detected']+=not matches and not n
                agg['false_single']+=not matches and n==1
                agg['missed_unresolved']+=not matches and n>1
                agg['matched_single']+=bool(matches) and n==1
                agg['false_gap']+=bool(matches) and n==0
            out[pol+'/'+str(b)]=agg
    return out
if __name__=='__main__':print(json.dumps(stress(read('inputs/pool.json')),indent=2))
