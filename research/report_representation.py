"""Independent I1 consistency checks on public facts. No labels or trial imports."""
from itertools import combinations,product
from math import comb
import sys

from phase4_io import FLAGS,canonical,check,digest,parse
from audit_space import universe,coord


def atom_sets(c):
    domain=universe(c)
    atoms={("has",name):{x for x in domain if x[i]} for i,name in enumerate(c["known_symbols"])}
    for n in c["size_eq"]:
        atoms["size_eq",n]={x for x in domain if sum(x)==n}
    if c["arm"]=="G1":atoms["other_eq",1]={x for x in domain if x[-1]==1}
    return atoms


def independent(c,rows):
    domain=universe(c)
    atoms=atom_sets(c)
    yes,no=({coord(c,r["methods"]) for r in rows if r["answer"]==a} for a in ("include","exclude"))
    width=4 if c["arm"]=="W4" else 3
    terms={}
    for n in range(1,width+1):
        for keys in combinations(atoms,n):
            for negs in product([False,True],repeat=n):
                group=frozenset(set.intersection(*(set(domain)-atoms[k] if inv else atoms[k]
                                                  for k,inv in zip(keys,negs))))
                if not group or group&no:continue
                term=sorted([[*k,inv] for k,inv in zip(keys,negs)],key=canonical)
                alts=terms.setdefault(group,[])
                if not alts or len(alts[0])==n:alts.append(term)
    count=sum(comb(len(terms),n) for n in range(1,4))
    check(count<=200000000,"incomplete")
    best={}
    for n in range(1,4):
        for selected in combinations(terms,n):
            union=frozenset.union(*selected)
            if not yes<=union:continue
            length=sum(len(terms[t][0]) for t in selected)
            if union in best and best[union][0][:2]<(length,n):continue
            for options in product(*(terms[t] for t in selected)):
                rule=sorted(options,key=canonical)
                depth=max(1+int(len(t)>1)+int(any(l[2] for l in t)) for t in rule)+int(n>1)
                rank=(length,n,depth,canonical(rule))
                if union not in best or rank<best[union][0]:best[union]=(rank,rule)
    rules={"".join(str(int(x in group)) for x in domain):r for group,(_,r) in best.items()}
    return dict(masks=len(terms),combinations=count,rules=rules,
                status="investigating" if len(rules)>1 else "candidate_only" if rules else "hypothesis_gap")


def inspect_probe(c,rows,probe,pool):
    target=coord(c,probe["methods"])
    i=universe(c).index(target)
    negatives={r["id"]:coord(c,r["methods"]) for r in rows if r["answer"]=="exclude"}
    atoms=atom_sets(c)
    cover=[]
    for key,members in atoms.items():
        reverse=target not in members
        excluded=sorted(k for k,x in negatives.items() if (x in members)==reverse)
        cover.append(dict(literal=[*key,reverse],excluded=excluded))
    cover.sort(key=lambda x:canonical(x["literal"]))
    def minimum(ids):
        # For every negative, at least one literal must distinguish it from the probe.
        for n in range(len(cover)+1):
            for chosen in combinations(cover,n):
                if all(any(k in item["excluded"] for item in chosen) for k in ids):
                    return dict(minimum=n,witness=[item["literal"] for item in chosen],
                                within_width=n<=(4 if c["arm"]=="W4" else 3))
        return dict(minimum=None,witness=None,within_width=False)
    votes=sum(v[i]=="1" for v in pool["rules"])
    return dict(index=i,probe=probe["id"],state=list(target),coverage=cover,**minimum(negatives),
                leave_one_out={k:minimum(set(negatives)-{k}) for k in negatives},
                include=votes,exclude=len(pool["rules"])-votes,total=len(pool["rules"]))


def audit(records):
    checks=records["checks"]
    check(set(checks)=={t+"/"+a for t in ("N0","M") for a in ("G0","G1","W4")},"public branches")
    summary={}
    for key,item in checks.items():
        job=item["exposed"]
        check(item["input"]==digest(job) and job["track"]["teach"] is False,"input")
        a,b=job["small"],job["large"]
        rows=job["rows"]
        small=independent(a,rows)
        large=independent(b,rows)
        indexes=[universe(b).index(x) for x in universe(a)]
        check({"".join(v[i] for i in indexes) for v in large["rules"]}==set(small["rules"]),"restriction")
        dx=inspect_probe(a,rows,job["probe"],small)
        output=dict(FLAGS,track=job["track"]["id"],arm=a["arm"],evidence=digest(rows),
                    small=small,large=large,diagnostic=dx,restriction_equal=True)
        check(digest(output)==item["output_hash"] and digest(small)==item["small_hash"]
              and digest(large)==item["large_hash"] and digest(dx)==item["diagnostic_hash"],"disagreement "+key)
        summary[key]=dict(D24=small["combinations"],D32=large["combinations"],
                          full_vectors=True,representatives=True,cover=True,restriction=True)
    return dict(FLAGS,input=digest(records),passed=True,checks=summary)


if __name__=="__main__":
    sys.stdout.buffer.write(canonical(audit(parse(sys.stdin.buffer.read()))))
