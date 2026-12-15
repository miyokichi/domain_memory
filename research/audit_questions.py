"""Post-seal reconstruction by set filtering. No synthesis imports."""
from phase4_io import FLAGS,check,fields,hashed,read,digest,KIT
from audit_space import coord,universe,enumerate_sets


def audit(record,modules,inp,out):
    files=sorted(["phase4_io.py","input.json",*modules])
    check(record==dict(FLAGS,files=files,reads=files,input=digest(inp),output_hash=digest(out)),"job mismatch")


def inspect_pool(p,saved,plan,c,common):
    rows=common["purposes"][p]
    projected=dict(c,purposes=[p])
    job=dict(config=projected,purpose=p,scope=common["scope"],facts=rows)
    pool=saved["pool"]
    check(job==saved["exposed"] and pool["config"]==projected and pool["purpose"]==p and
          pool["evidence"]==sorted(rows,key=lambda r:r["id"]),"initial facts")
    audit(saved["audit"],["rule_space.py"],job,pool)
    formulas,count=enumerate_sets(c,rows)
    identity=dict(scope=common["scope"],purpose=p,feature="presence-other-v1",grammar="dnf-v1",
                  syntax={k:c[k] for k in ("atoms","allow_negation","size_eq","max_terms",
                                           "max_literals_per_term")},
                  symbols=c["known_symbols"],domain=[list(x) for x in universe(c)])
    expected={digest(dict(identity,vector=v)):dict(bits=v,rule=r) for v,r in formulas.items()}
    check(expected==pool["groups"] and identity==pool["identity"] and pool["status"]==
          ("candidate_only" if len(expected)==1 else "investigating"),"candidate membership/representative")
    check(count==pool["combinations"]==plan["combinations"]<=c["max_term_combinations"]
          and plan["masks"]==pool["masks"] and plan["status"]=="planned","incomplete")
    audit(plan["audit"],["rule_space.py"],dict(job,plan=True),{k:v for k,v in plan.items() if k!="audit"})
    return {k:r["bits"] for k,r in expected.items()}


def power(votes,index):
    n=sum(v[index]=="1" for v in votes.values())
    return n*(len(votes)-n)


def tally(votes,columns,sizes,initial):
    def potential(group,q):
        if not group:return None
        return sum(power(votes,j)>0 and power(group,j)==0 for key,j in columns.items() if key!=q)
    result={}
    for q,i in columns.items():
        yes={k:v for k,v in votes.items() if v[i]=="1"}
        no={k:v for k,v in votes.items() if k not in yes}
        result[q]=dict(include=len(yes),exclude=len(no),power=power(votes,i),cost=1,size=sizes[q],
                       initial=initial[q],new_include=potential(yes,q),new_exclude=potential(no,q),
                       kind=("shared" if initial[q]==0 else "split" if power(votes,i)>0 else "challenge"))
    return result


def choose(policy,t,used,budget,n):
    if not n:return None,"hypothesis_gap"
    if not t:return None,"exhausted"
    if used>=budget:return None,"budget"
    common=sorted((r["size"],q) for q,r in t.items() if r["initial"]==0)
    if policy=="reserve" and used==budget-1 and used>0 and n>1 and common:return common[0][-1],None
    split=sorted((-r["power"],q) for q,r in t.items() if r["power"])
    if split:return split[0][1],None
    if policy=="split":return None,"no_split"
    return sorted((-r["initial"],r["size"],q) for q,r in t.items())[0][-1],None


def micro(data):
    small=data["one_symbol"]
    cfg=dict(known_symbols=small["symbols"],other_counts=small["other_counts"],size_eq=[],
             atoms=small["atoms"],allow_negation=True,max_terms=small["max_terms"],
             max_literals_per_term=small["max_literals_per_term"])
    check([coord(cfg,x) for x in small["vector_order"]]==universe(cfg),"small domain")
    for facts,key in [([],"unconstrained_vectors"),(small["evidence"],"remaining_vectors")]:
        check(sorted(enumerate_sets(cfg,facts)[0])==small[key],"small vectors")
    q=data["question_control"]
    order=q["question_order"]
    sizes=dict(zip(order,q["question_sizes"]))
    histories={}
    for policy in ("split","challenge","reserve"):
        votes=dict(enumerate(q["votes"]))
        cols={k:i for i,k in enumerate(order)}
        initial={k:power(votes,i) for k,i in cols.items()}
        trace=[]
        for _ in range(q["budget"]):
            t=tally(votes,cols,sizes,initial)
            key,_=choose(policy,t,len(trace),q["budget"],len(votes))
            trace.append(key)
            i=cols.pop(key)
            votes={k:v for k,v in votes.items() if (v[i]=="1")==(q["answers"][i]=="include")}
        check(trace==q[policy+"_trace"] and (policy!="reserve" or len(votes)==q["remaining_after_reserve"]),
              "shared premise control")
        histories[policy]=dict(trace=trace,remaining=len(votes))
    return dict(one_symbol=True,votes=histories)


def inspect_history(w,key,h,withdraw,pool,vectors,questions,columns,answers):
    p,policy,b=key.split("/")
    branch=[p,policy,int(b)]
    sizes={q["id"]:len(q["methods"]) for q in questions}
    initial={k:power(vectors,i) for k,i in columns.items()}
    log=[]
    parent=None
    locks={}
    kinds=[]
    def inspect(item,s,revoked):
        job=dict(pool=pool,questions=questions,policy=policy,budget=int(b),parent=parent,answers=log,withdraw=revoked)
        audit(item["audit"],["question_plan.py","rule_space.py"],job,s)
        live=vectors.copy()
        facts=[r["id"] for r in pool["evidence"]]
        rejected={}
        rem=columns.copy()
        for a in log:
            i=rem.pop(a["qid"])
            if a["ref"] in revoked:continue
            ref=digest([branch,a])
            facts.append(ref)
            bad={k for k,v in live.items() if (v[i]=="1")!=(a["answer"]=="include")}
            rejected.update(dict.fromkeys(bad,ref))
            for k in bad:del live[k]
        t=tally(live,rem,sizes,initial)
        choice,reason=choose(policy,t,len(log),int(b),len(live))
        head=digest([pool["evidence"],log,revoked])
        expected=dict(ids=sorted(live),branch=branch,table=t,active=facts,rejected=rejected,
                      selected=choice,stop=reason,head=head,parent=parent,cost=len(log),facts=len(facts),
                      snapshot_id=digest([branch,parent,head,sorted(live)]))
        check(all(s[k]==v for k,v in expected.items()) and set(s)==set(expected)|{"prompt","tie_break"}
              and bool(s["prompt"])==bool(choice),"step "+key)
        return live,choice

    for j,item in enumerate(h):
        s=item["before"]
        live,choice=inspect(item,s,[])
        parent=s["snapshot_id"]
        check(bool(choice)==(j<len(h)-1),"continued past stop")
        if not choice:
            fields(item,"audit before")
            break
        fields(item,"audit before lock reply responder")
        name=key.replace("/","_")+"_"+str(j+1)+".json"
        check(hashed(w/name)==item["lock"] and read(w/name)==dict(FLAGS,**s),"selection lock")
        locks[name]=item["lock"]
        a=dict(purpose=p,qid=choice,answer=answers[choice],ref="responder/answers.json#"+p+"/"+choice)
        check(a==item["reply"],"wrong response")
        audit(item["responder"],["synthetic_responder.py"],
              dict(purpose=p,qid=choice,table=(KIT/"responder/answers.json").read_bytes().hex()),a)
        log.append(a)
        kinds.append(s["table"][choice]["kind"])
    if log:
        rev=[log[0]["ref"]]
        restored,_=inspect(withdraw,withdraw["after"],rev)
        check(withdraw["withdraw"]==rev and not withdraw["old_current"] and
              withdraw["returned"]==sorted(set(restored)-set(live)),"withdrawal")
    else:check(withdraw is None,"extra withdrawal")
    trace=[a["qid"] for a in log]
    issues={}
    for q in set(columns)-set(trace):
        wrong=sorted(k for k,v in live.items() if (v[columns[q]]=="1")!=(answers[q]=="include"))
        if wrong:issues[q]=dict(kind="common_error" if len(wrong)==len(live) else "unresolved",wrong=wrong)
    consistent=[k for k,v in live.items() if all((v[i]=="1")==(answers[q]=="include") for q,i in columns.items())]
    info=dict(initial=len(vectors),remaining=len(live),questions=trace,cost=len(trace),facts=12+len(trace),
              kinds=kinds,unasked=issues,consistent_with_all=len(consistent),stop=s["stop"])
    return live,info,locks
