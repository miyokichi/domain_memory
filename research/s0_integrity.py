"""Post-seal audit of the archive using independent sets. No trial imports."""
from itertools import product
from phase4_io import FLAGS,canonical,check,digest,text,sha256
from audit_space import universe,coord
from report_representation import independent,inspect_probe
from s0_metrics import TRACKS,ARMS,ANS,conditions,anchor


def state(c,methods,complete=True):
    check(complete is True and isinstance(methods,list) and all(map(text,methods))
          and len(methods)==len(set(methods)),"invalid methods")
    x=coord(c,methods)
    check(x[-1] in c["other_counts"],"domain")
    return x


def issue(c,rows,count=None,complete=True,failed=False):
    if failed:return "error"
    facts={}
    features={}
    for r in rows:
        key=frozenset(r["methods"])
        facts.setdefault(key,set()).add(r["answer"])
        features.setdefault(state(c,r["methods"]),set()).add(r["answer"])
    if any(len(x)>1 for x in facts.values()):return "evidence_conflict"
    if any(len(x)>1 for x in features.values()):return "representation_gap"
    if not complete:return "search_incomplete"
    if count==0:return "hypothesis_gap"
    if count==1:return "candidate_only"
    if count is not None:return "investigating"
    return None


def frozen(node,head):
    return node["snapshot_id"]==head==digest({k:v for k,v in node.items() if k!="snapshot_id"})


def validate_rows(history,rows,blocked,excluded):
    check(len(rows)==162 and set(history)==set(conditions()),"C11 row count")
    trials={k:{} for k in history}
    index={}
    for r in rows:
        k,i,case=r["series"],r["state_index"],r["input_id"]
        check(k in trials and text(case) and case not in excluded and case not in trials[k]
              and type(i) is int and 0<=i<32 and i not in blocked and
              index.setdefault(case,i)==i,"C11 input identity or collision")
        snap=history[k]
        check(snap["snapshot_id"]==r["snapshot_id"],"C12 source")
        if r["status"]=="error":
            check(r.get("prediction") in (None,"error"),"C13 failed row")
        else:
            check(r["status"]=="ok","C13 row status")
            vectors=snap["vectors"]
            pos={g for g,bits in vectors.items() if bits[i]=="1"}
            neg=set(vectors)-pos
            expected="hold" if not vectors or (pos and neg) else "include" if pos else "exclude"
            reason="no_candidate" if not vectors else "disagreement" if pos and neg else "unanimous_hypothesis"
            check(r["prediction"]==expected and r["basis"]==reason and
                  r["groups"]==dict(include=sorted(pos),exclude=sorted(neg)) and
                  r["hold_reason"]==(reason if expected=="hold" else None),"C12 fixed vote mismatch")
        trials[k][case]=r
    check(len(index)==len(set(index.values()))==6 and all(set(t)==set(index) for t in trials.values()),"C11 coverage")
    return trials


def verify_access(log,inputs,outputs):
    allowed={"input.json","phase4_io.py","rule_space.py","question_plan.py","representation_space.py",
             "representation_seed.py","representation_trial.py","representation_probe.py",
             "representation_rebuild.py","representation_prefix.py"}
    check(log["files"]==log["reads"] and set(log["reads"])<=allowed and
          log["input"]==digest(inputs) and log["output_hash"]==digest(outputs),"C12 exposure mismatch")


def trial_config(arm,domain):
    return dict(version="DM4C-synthetic-01",arm=arm,domain=domain,known_symbols=list("BTD"),
                other_counts=list(range(3 if domain=="D24" else 4)),atoms=["has","size_eq"],
                size_eq=list(range(6)),allow_negation=True,added=[["other_eq",1]] if arm=="G1" else [],
                max_literals_per_term=4 if arm=="W4" else 3,max_terms=3,diagnostic_only=arm=="W4",
                max_term_combinations=200000000)


def inspect_vote(c,key,scope,q,refs,rules,vectors,vote,log,reply,after):
    track=key.split("/")[0]
    domain=universe(c)
    idx=domain.index(state(c,q["methods"],q["complete"]))
    yes={g for g,v in vectors.items() if v[idx]=="1"}
    no=set(vectors)-yes
    votes={k:"include" if k in yes else "exclude" for k in vectors}
    choices={"include":dict(remaining=len(yes),reject=sorted(no)),
             "exclude":dict(remaining=len(no),reject=sorted(yes))}
    check(frozen(vote,vote["snapshot_id"]) and vote["votes"]==votes and
          vote["scope"]==scope and vote["track"]==track and vote["question"]==q and
          vote["parent"]==log["parent"] and vote["evidence"]==digest(refs) and
          vote["grammar"]==digest(c) and vote["candidate_hash"]==digest(rules) and
          vote["cost"]==1 and vote["if_answer"]==choices and vote["include"]==len(yes)
          and vote["exclude"]==len(no) and vote["power"]==len(yes)*len(no) and
          vote["kind"]==("unidentifiable" if not vectors else "split" if yes and no else "shared"),"C08 precommit")
    verify_access(log["worker"],dict(config=c,scope=scope,track=track,evidence_refs=refs,
                  rules=rules,question=q,parent=vote["parent"]),vote)
    actual=choices[reply["answer"]]
    check(after["rejected"]==actual["reject"] and after["live"]==sorted(set(vectors)-set(actual["reject"]))
          and len(after["live"])==actual["remaining"] and not after["autonomous"] and
          after["cost_spent"]==1 and after["mode"]=="exogenous_prefix","C08 rejection or cost")


def cid_map(c,scope,rules):
    domain=universe(c)
    return {digest(dict(grammar=c,scope=scope,order=domain,vector=v)):v for v in rules}


def audit_archive(d):
    """Reconstruct full D24/D32 sets before applying any released prefixes."""
    archive=d["archive"]
    entries=lambda name:archive[name]["items"]
    hist=entries("history")
    prior=entries("pools")
    qlist=d["questions"]["items"]
    probe=d["probe"]
    check([q["id"] for q in qlist]==["c01","c02"] and probe["id"]=="f04","C05 release order")
    check(set(hist)==set(conditions()) and set(prior)=={k.rsplit("/",1)[0] for k in hist},"C07 coverage")
    expected={}
    dx={}
    initial={}
    seeds={}
    for purpose,n12,n16 in (("M4",238,30),("N9",34,1)):
        rows=archive["manifest"]["initial"][purpose]["facts"]
        check(len(rows)==16 and all(r["id"].startswith(purpose+"-") for r in rows),"C05 origin")
        a=trial_config("G0","D24")
        check(len(independent(a,rows[:12])["rules"])==n12 and len(independent(a,rows)["rules"])==n16,
              "C02 baseline")
        if purpose=="N9":
            core=[r for r in rows if r["id"] in {f"N9-r{i}" for i in range(1,5)}]
            cover=inspect_probe(a,core,probe,{"rules":{}})
            check(len(core)==4 and all(r["answer"]=="exclude" for r in core) and cover["minimum"]==4
                  and all(x["within_width"] for x in cover["leave_one_out"].values()),"C03 local bound")
    for track,arm in product(TRACKS,ARMS):
        key=track+"/"+arm
        purpose=TRACKS[track]
        seed=prior[key]["input"]
        scope=archive["manifest"]["initial"][purpose]["scope"]
        rows=list(archive["manifest"]["initial"][purpose]["facts"])
        if track=="N1":
            e=d["teaching"]
            check(e["purpose"]==purpose and e["case_id"]==probe["id"] and e["applies_to_track"]==track
                  and e["scope"]=="common/"+purpose and e["synthetic"] and e["answer"]=="include","C05 teaching")
            rows.append(dict(id=e["id"],methods=probe["methods"],answer=e["answer"],ref=e["source"]))
        a,c=trial_config(arm,"D24"),trial_config(arm,"D32")
        check(seed==dict(small=a,large=c,scope=scope,rows=rows,probe=probe,
              track=dict(id=track,purpose=purpose,teach=track=="N1")) and
              not issue(c,rows),"C04/C05 grammar or evidence")
        small=independent(a,rows)
        large=independent(c,rows)
        domain=universe(c)
        indexes=[domain.index(x) for x in universe(a)]
        check({"".join(v[i] for i in indexes) for v in large["rules"]}==set(small["rules"]),"C06 restriction")
        out=prior[key]["output"]
        diagnostic=inspect_probe(a,rows,probe,small)
        check(small==out["small"] and large==out["large"] and
              diagnostic==out["diagnostic"]==entries("diagnostic")[key],"C03/C07 representative or diagnostic")
        verify_access(entries("r1_initial_audit")[key]["worker"],seed,out)
        dx[key]=diagnostic
        ix=universe(a).index(coord(a,probe["methods"]))
        expected["D24/"+key+"/0"]=anchor(small["rules"],ix)
        seeds[key]=small["rules"]
        initial[key]=large["rules"]
        live=large["rules"]
        refs=[digest(x) for x in rows]
        facts=[]
        for n in range(3):
            path=key+"/"+str(n)
            node=hist[path]
            if n:
                question=qlist[n-1]
                q=question["id"]
                before=entries("before_"+q)[key]
                after=entries("after_"+q)[key]
                event=d[q]
                replies=[r for r in event["records"] if r["purpose"]==purpose]
                check(event["id"]==q and len(replies)==1 and replies[0]["scope"]=="common/"+purpose
                      and replies[0]["answer"] in ANS,"C05 purpose")
                reply=replies[0]
                fact=dict(question=q,methods=question["methods"],record=reply,source=event["source"])
                facts.append(fact)
                log=entries("r"+str(n)+"_audit")[key]
                inspect_vote(c,key,scope,question,refs,live,vectors,before,log,reply,after)
                check(frozen(after,node["transition"]) and after["parent"]["snapshot_id"]==before["snapshot_id"]
                      and node["precommit"]==before["snapshot_id"] and after["confirmation"]==fact,"C08 response")
                change=entries("r3_audit")[path]
                verify_access(change["worker"],dict(config=c,scope=scope,track=track,evidence_refs=refs,rules=live,
                              question=question,source=event["source"],record=reply,parent=after["parent"]),after)
                refs.append(digest(fact))
                pos=domain.index(coord(c,question["methods"]))
                live={v:r for v,r in live.items() if (v[pos]=="1")==(reply["answer"]=="include")}
                check(live==after["rules"] and after["evidence_refs"]==refs and node["rejected"]==after["rejected"]
                      and node["parent"]==hist[key+"/"+str(n-1)]["snapshot_id"],"C07 filtering")
            vectors=cid_map(c,scope,live)
            check(frozen(node,node["snapshot_id"]) and node["vectors"]==vectors and node["grammar"]==digest(c)
                  and node["rule_hash"]==digest(live) and node["scope"]==scope and node["series"]==key
                  and node["branch"]==str(n) and node["cost_spent"]==n and node["active"]==facts
                  and node["evidence_refs"]==refs and node["status"]==issue(c,rows,len(vectors)),"C07 state")
            expected["D32/"+path]=anchor(live,domain.index(coord(c,probe["methods"])))
        check(archive["history"]["main_heads"][key]==node["snapshot_id"],"C10 head")
    check(dx["N0/G0"]["minimum"]==4 and dx["N0/G0"]["include"]==0,"C03 global")
    audit_withdrawals(d,initial)
    return expected,dx,seeds


def audit_withdrawals(d,initial):
    archive=d["archive"]
    hist=archive["history"]["items"]
    wd=archive["withdrawals"]["items"]
    check(len(wd)==21,"C10 count")
    for key in initial:
        track,arm=key.split("/")
        c=trial_config(arm,"D32")
        domain=universe(c)
        root=hist[key+"/2"]
        for op in (["R1","R2","RT"] if track=="N1" else ["R1","R2"]):
            path=key+"/"+op
            item=wd[path]
            parent=wd[key+"/R1"] if op=="R2" else root
            source="N0/"+arm if op=="RT" else key
            keep={"R1":1,"R2":0,"RT":2}[op]
            active=root["active"][:keep]
            removed=([d["teaching"]["id"]] if op=="RT" else
                     [r["record"]["id"] for r in reversed(root["active"][keep:])])
            rules={v:t for v,t in initial[source].items() if all(
                (v[domain.index(coord(c,event["methods"]))]=="1")==(event["record"]["answer"]=="include")
                for event in active)}
            head=archive["withdrawals"]["heads"][path]
            target=hist[source+"/"+str(keep)]
            check(frozen(item,head) and not frozen(parent,head) and parent["snapshot_id"]==item["parent"]
                  and item["active"]==active and item["withdrawn"]==removed and
                  item["scope"]==root["scope"] and item["evidence_refs"]==target["evidence_refs"]
                  and item["vectors"]==cid_map(c,item["scope"],rules)==target["vectors"]
                  and item["rule_hash"]==digest(rules) and item["status"]==target["status"]
                  and archive["r3_audit"]["items"][path]["obsolete_rejected"],"C10 withdrawal")


def transfer_check(d):
    c=trial_config("G0","D32")
    domain=universe(c)
    blocked={i for i,x in enumerate(domain) if x[-1]<3}
    excluded=set()
    for r in [d["probe"],*d["questions"]["items"]]:
        blocked.add(domain.index(state(c,r["methods"],r["complete"])))
        excluded.add(r["id"])
    check(len(blocked)==26,"C11 exclusions")
    history=d["archive"]["history"]["items"]
    basis=dict(FLAGS,fit=d["predictions"]["fit"],known=c["known_symbols"],other=c["other_counts"],
               blocked=sorted(blocked),excluded_ids=sorted(excluded),
               snapshots={k:dict(snapshot_id=v["snapshot_id"],vectors=v["vectors"]) for k,v in history.items()})
    check(sha256(canonical(basis)+b"\n").hexdigest()==d["predictions"]["basis_sha256"],"C12 basis")
    return validate_rows(history,d["predictions"]["rows"],blocked,excluded)


def full_counterfactual(d,seeds):
    """Post-seal only. A full truth table must belong to the exhaustive D24 N0 set."""
    rows=d["archive"]["manifest"]["initial"]["N9"]["facts"]
    c=trial_config("G0","D24")
    labels=d["legacy_gold"]
    truth={**labels["primary"]["N9"],**labels["counterfactual_overrides"]["N9"]}
    cards=d["legacy_cards"]["items"]
    check(len(cards)==8 and set(truth)=={r["id"] for r in cards} and set(truth.values())<=set(ANS),"legacy labels")
    facts={coord(c,r["methods"]):r["answer"] for r in rows}
    facts.update({coord(c,r["methods"]):truth[r["id"]] for r in cards})
    check(set(facts)==set(universe(c)),"legacy coverage")
    target="".join("1" if facts[x]=="include" else "0" for x in universe(c))
    return {arm:dict(states=24,exact_possible=target in seeds["N0/"+arm]) for arm in ARMS}
