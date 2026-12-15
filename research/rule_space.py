"""Bounded DNF synthesis. No answer source, final inputs, or scoring imports."""
from itertools import product, combinations
from math import comb
from phase4_io import canonical,digest,fields,check,text


def states(c):
    return [list(x) for x in product(*([[0,1]]*len(c["known_symbols"])),c["other_counts"])]


def feature(c,methods,status="complete",unmodified=False):
    check(status=="complete" and isinstance(methods,list) and all(map(text,methods))
          and len(set(methods))==len(methods) and (methods or unmodified is True),"incomplete methods")
    symbols=c["known_symbols"]
    other=len(set(methods)-set(symbols))
    check(other in c["other_counts"],"out_of_domain")
    return [int(x in methods) for x in symbols]+[other]


def literals(c):
    for op in c["atoms"]:
        for arg in c["known_symbols"] if op=="has" else c["size_eq"]:
            for neg in range(1+int(c["allow_negation"])):
                yield [op,arg,bool(neg)]


def mask(c,domain,lit):
    op,arg,neg=lit
    return sum(1<<i for i,x in enumerate(domain)
               if bool(x[c["known_symbols"].index(arg)] if op=="has" else sum(x)==arg)!=neg)


def bits(m,width):
    return format(m,"0%db"%width)[::-1]


def vector(c,rule):
    domain=states(c)
    legal={canonical(l):mask(c,domain,l) for l in literals(c)}
    check(type(rule)==list and 0<len(rule)<=c["max_terms"] and
          len(set(map(canonical,rule)))==len(rule),"rule")
    out=0
    for term in rule:
        check(type(term)==list and 0<len(term)<=c["max_literals_per_term"],"term")
        value=(1<<len(domain))-1
        seen=set()
        for lit in term:
            check(type(lit)==list and canonical(lit) in legal and canonical(lit[:2]) not in seen,"literal")
            seen.add(canonical(lit[:2]))
            value &= legal[canonical(lit)]
        out |= value
    return bits(out,len(domain))


def evidence(c,rows):
    seen=set()
    by_state={}
    issues=[]
    for r in sorted(rows,key=lambda x:x["id"]):
        fields(r,"id methods answer ref")
        check(text(r["id"]) and r["id"] not in seen and text(r["ref"]) and
              r["answer"] in ("include","exclude"),"confirmation")
        seen.add(r["id"])
        x=tuple(feature(c,r["methods"],unmodified=True))
        for old in by_state.setdefault(x,[]):
            diff=sorted(set(old["methods"])^set(r["methods"]))
            if r["answer"]!=old["answer"]:
                issues.append(dict(status="representation_gap" if diff else "evidence_conflict",
                                   core=[old["id"],r["id"]],lost=diff))
        by_state[x].append(r)
    if issues:return min(issues,key=lambda x:x["status"])
    return {k:v[0]["answer"] for k,v in by_state.items()}


def search(c,rows,plan=False,explain=True):
    facts=evidence(c,rows)
    if "status" in facts:return facts
    domain=states(c)
    pos,neg=(sum(1<<i for i,x in enumerate(domain) if facts.get(tuple(x))==a)
             for a in ("include","exclude"))
    atoms=sorted(literals(c),key=canonical)
    masks=[mask(c,domain,l) for l in atoms]
    terms={}
    for n in range(1,c["max_literals_per_term"]+1):
        for ix in combinations(range(len(atoms)),n):
            m=(1<<len(domain))-1
            for i in ix:m &= masks[i]
            if not m or m&neg:continue
            term=[atoms[i] for i in ix]
            depth=1+int(n>1)+int(any(l[2] for l in term))
            # Longer equivalents cannot win. Depth ties can be hidden by a deeper sibling.
            length,choices=terms.setdefault(m,(n,{}))
            if length==n:
                key=canonical(term)
                if depth not in choices or key<choices[depth][0]:choices[depth]=(key,term)
    count=sum(comb(len(terms),k) for k in range(1,c["max_terms"]+1))
    info=dict(combinations=count,masks=len(terms))
    if count>c["max_term_combinations"]:return dict(info,status="search_incomplete")
    if plan:return dict(info,status="planned")
    best={}
    for k in range(1,c["max_terms"]+1):
        for group in combinations(terms,k):
            union=0
            for m in group:union |= m
            if union&pos!=pos:continue
            length=sum(terms[m][0] for m in group)
            if union in best and best[union][0][:2]<(length,k):continue
            limit=max(min(terms[m][1]) for m in group)
            picked=sorted(min(t for d,t in terms[m][1].items() if d<=limit) for m in group)
            rank=(length,k,limit+int(k>1),[x[0] for x in picked])
            if union not in best or rank<best[union][0]:
                best[union]=(rank,[x[1] for x in picked])
    info["rules"]={bits(m,len(domain)):r for m,(_,r) in best.items()}
    if best:return dict(info,status="candidate_only" if len(best)==1 else "investigating")
    if explain:
        core=sorted(rows,key=lambda r:r["id"])
        for row in core[:]:
            remaining=[r for r in core if r!=row]
            if search(c,remaining,explain=False)["status"]=="hypothesis_gap":core=remaining
        info["core"]=[r["id"] for r in core]
    return dict(info,status="hypothesis_gap")


def predict(data):
    c=data["config"]
    rows=sorted(data["facts"],key=lambda r:r["id"])
    info=search(c,rows,data.get("plan",False))
    if "rules" not in info:return info
    identity=dict(scope=data["scope"],purpose=data["purpose"],feature="presence-other-v1",
                  grammar="dnf-v1",syntax={k:c[k] for k in ("atoms","allow_negation","size_eq",
                  "max_terms","max_literals_per_term")},symbols=c["known_symbols"],domain=states(c))
    groups={digest(dict(identity,vector=b)):dict(bits=b,rule=r) for b,r in info.pop("rules").items()}
    return dict(info,config=c,evidence=rows,identity=identity,purpose=data["purpose"],groups=groups)
