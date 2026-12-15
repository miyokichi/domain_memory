"""Pure 4C finite grammar. The protocol supplies every atom, width and budget."""
from itertools import combinations
from math import comb

from phase4_io import check, canonical
from rule_space import states, feature, evidence, literals, mask, bits


def config(protocol,arm,domain):
    spec=protocol["arms"][arm]
    base=protocol["common_atoms"]
    check(base["has"]==protocol["known"] and set(base)=={"has","size_eq"},"base grammar")
    check(spec["add_atoms"] in ([],[["other_eq",1]]),"unsupported atom")
    return dict(version=protocol["protocol"],arm=arm,domain=domain,known_symbols=protocol["known"],
                other_counts=protocol["domains"][domain],atoms=["has","size_eq"],size_eq=base["size_eq"],
                allow_negation=protocol["allow_literal_negation"],added=spec["add_atoms"],
                max_literals_per_term=spec["max_literals_per_term"],max_terms=protocol["max_terms"],
                diagnostic_only=spec.get("diagnostic_only",False),
                max_term_combinations=protocol["max_term_combinations_per_pool"])


def literal_masks(c):
    domain=states(c)
    result=[(l,mask(c,domain,l)) for l in literals(c)]
    for op,n in c["added"]:
        check(op=="other_eq" and type(n) is int and n==1,"unknown predicate")
        for inv in (False,True):
            result.append(([op,n,inv],sum(1<<i for i,x in enumerate(domain) if (x[-1]==n)!=inv)))
    return sorted(result,key=lambda pair:canonical(pair[0]))


def evaluate(c,rule):
    allowed={canonical(l):m for l,m in literal_masks(c)}
    width=len(states(c))
    check(type(rule) is list and 0<len(rule)<=c["max_terms"],"rule width")
    seen=set()
    value=0
    for term in rule:
        check(type(term) is list and 0<len(term)<=c["max_literals_per_term"],"term width")
        used=set()
        product=(1<<width)-1
        for lit in term:
            check(type(lit) is list and canonical(lit) in allowed and canonical(lit[:2]) not in used,"literal")
            used.add(canonical(lit[:2]))
            product &= allowed[canonical(lit)]
        key=canonical(sorted(term,key=canonical))
        check(key not in seen,"duplicate term")
        seen.add(key)
        value |= product
    return bits(value,width)


def status(count):
    return "hypothesis_gap" if not count else "candidate_only" if count==1 else "investigating"


def term_table(c,negative):
    # For a fixed mask only minimum length can win. Keep a representative
    # at each depth because another term can hide the depth difference.
    table={}
    atoms=literal_masks(c)
    for n in range(1,c["max_literals_per_term"]+1):
        for combo in combinations(atoms,n):
            m=combo[0][1]
            for _,v in combo[1:]:
                m &= v
            if not m or m&negative:continue
            size,options=table.setdefault(m,(n,{}))
            if n>size:continue
            term=[lit for lit,_ in combo]
            depth=1+int(n>1)+int(any(l[2] for l in term))
            key=canonical(term)
            if depth not in options or key<options[depth][0]:options[depth]=(key,term)
    return table


def synthesize(c,rows,plan_only=False):
    constraints=evidence(c,rows)
    if "status" in constraints:return constraints
    domain=states(c)
    pos,neg=(sum(1<<i for i,x in enumerate(domain) if constraints.get(tuple(x))==label)
             for label in ("include","exclude"))
    table=term_table(c,neg)
    sizes=range(1,c["max_terms"]+1)
    count=sum(comb(len(table),n) for n in sizes)
    plan=dict(masks=len(table),combinations=count)
    if count>c["max_term_combinations"]:return dict(plan,status="search_incomplete")
    if plan_only:return dict(plan,status="planned")
    best={}
    prepared=[(m,n,min(opts),opts) for m,(n,opts) in table.items()]
    for n in sizes:
        for group in combinations(prepared,n):
            union=group[0][0]
            if n>=2:union |= group[1][0]
            if n==3:union |= group[2][0]
            if union&pos!=pos:continue
            length=sum(t[1] for t in group)
            if union in best and best[union][0][:2]<(length,n):continue
            limit=max(t[2] for t in group)
            terms=sorted(min(v for d,v in t[3].items() if d<=limit) for t in group)
            rank=(length,n,limit+int(n>1),[k for k,_ in terms])
            if union not in best or rank<best[union][0]:
                best[union]=(rank,[term for _,term in terms])
    rules={bits(m,len(domain)):r for m,(_,r) in best.items()}
    return dict(plan,status=status(len(rules)),rules=rules)


def restrict(large,small,vectors):
    check(large["arm"]==small["arm"] and large["known_symbols"]==small["known_symbols"],"grammar drift")
    domain=states(large)
    indexes=[domain.index(x) for x in states(small)]
    check(all(len(v)==len(domain) and set(v)<={"0","1"} for v in vectors),"vector")
    return {"".join(v[i] for i in indexes) for v in vectors}


def diagnostic(c,rows,probe,pool=None):
    check(c["domain"]=="D24" and probe["complete"] is True,"diagnostic")
    domain=states(c)
    index=domain.index(feature(c,probe["methods"]))
    result=synthesize(c,rows) if pool is None else pool
    check("rules" in result,result["status"])
    negatives={r["id"]:domain.index(feature(c,r["methods"],unmodified=True))
               for r in rows if r["answer"]=="exclude"}
    coverage=[dict(literal=l,excluded=sorted(k for k,i in negatives.items() if not m&(1<<i)))
              for l,m in literal_masks(c) if m&(1<<index)]
    # Cover may exceed the arm width. It is a diagnostic, never an inserted rule.
    def cover(ids):
        for n in range(len(coverage)+1):
            for parts in combinations(coverage,n):
                if ids<=set().union(*(r["excluded"] for r in parts)):
                    return [r["literal"] for r in parts]
        return None
    def measure(ids):
        witness=cover(ids)
        return dict(witness=witness,minimum=len(witness) if witness is not None else None,
                    within_width=witness is not None and len(witness)<=c["max_literals_per_term"])
    yes=sum(v[index]=="1" for v in result["rules"])
    total=len(result["rules"])
    return dict(index=index,probe=probe["id"],state=domain[index],coverage=coverage,
                **measure(set(negatives)),leave_one_out={k:measure(set(negatives)-{k}) for k in sorted(negatives)},
                include=yes,exclude=total-yes,total=total)
