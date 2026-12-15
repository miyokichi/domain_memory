"""Independent reference enumeration with explicit sets of domain tuples."""
import itertools as it
from phase4_io import canonical


def universe(c):
    return [x+(n,) for x in it.product((0,1),repeat=len(c["known_symbols"])) for n in c["other_counts"]]


def coord(c,methods):
    return tuple(int(s in methods) for s in c["known_symbols"])+(sum(m not in c["known_symbols"] for m in methods),)


def enumerate_sets(c,rows):
    domain=universe(c)
    yes,no=({coord(c,r["methods"]) for r in rows if r["answer"]==a} for a in ("include","exclude"))
    base={}
    for i,s in enumerate(c["known_symbols"]):
        if "has" in c["atoms"]:base["has",s]={x for x in domain if x[i]==1}
    for n in c["size_eq"]:
        if "size_eq" in c["atoms"]:base["size_eq",n]={x for x in domain if sum(x)==n}
    terms={}
    for n in range(1,c["max_literals_per_term"]+1):
        for keys in it.combinations(base,n):
            for inv in it.product([False,True] if c["allow_negation"] else [False],repeat=n):
                members=frozenset(set.intersection(*(set(domain)-base[k] if v else base[k]
                                                     for k,v in zip(keys,inv))))
                if not members or not no.isdisjoint(members):continue
                term=sorted([[*k,v] for k,v in zip(keys,inv)],key=canonical)
                if members not in terms:terms[members]=[]
                if not terms[members] or len(terms[members][0])==n:terms[members].append(term)
    count=0
    winners={}
    for n in range(1,c["max_terms"]+1):
        for group in it.combinations(terms,n):
            count+=1
            covers=frozenset.union(*group)
            if not yes<=covers:continue
            cost=sum(len(terms[t][0]) for t in group)
            if covers in winners and winners[covers][0][:2]<(cost,n):continue
            for forms in it.product(*(terms[t] for t in group)):
                r=sorted(forms,key=canonical)
                d=max(1+int(len(t)>1)+max(l[2] for l in t) for t in r)+int(n>1)
                rank=(cost,n,d,canonical(r))
                if covers not in winners or rank<winners[covers][0]:winners[covers]=(rank,r)
    return {"".join("1" if x in covers else "0" for x in domain):r
            for covers,(_,r) in winners.items()},count
