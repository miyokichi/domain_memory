"""Independent S0 accounting. No access to candidate or prediction generators."""
from hashlib import sha256
from itertools import product
import re
from phase4_io import check

TRACKS={"N0":"N9","N1":"N9","M":"M4"}
ARMS=("G0","G1","W4")
ANS=("include","exclude")


def conditions():
    return [f"{t}/{a}/{n}" for t,a,n in product(TRACKS,ARMS,range(3))]


def anchor(vectors,index):
    ordered=sorted(set(vectors))
    raw=b"".join(v.encode("ascii")+b"\n" for v in ordered)
    return [len(ordered),sum(v[index]=="1" for v in ordered),sha256(raw).hexdigest()]


def check_anchors(data,expected):
    """Require one keyed triple per domain/track/arm/budget. Never match by value."""
    found={}
    def visit(obj,path):
        if isinstance(obj,dict):
            for key,val in obj.items():
                visit(val,path+[key])
        elif isinstance(obj,list):
            tokens=[v for key in path for v in re.split("[^A-Za-z0-9]+",key) if v]
            if len(obj)==3 and type(obj[0]) is int and type(obj[1]) is int and isinstance(obj[2],str):
                def single(options):
                    values=[v for v in tokens if v in options]
                    check(len(values)==1,"anchor coordinate")
                    return values[0]
                domain=single(("D24","D32"))
                budgets=[v for v in tokens if v in ("0","1","2")]
                if domain=="D24" and not budgets:budgets=["0"]
                check(len(budgets)==1 and re.fullmatch("[0-9a-f]{64}",obj[2]),"anchor encoding")
                key="/".join([domain,single(TRACKS),single(ARMS),budgets[0]])
                check(key not in found and key in expected and expected[key]==obj,"anchor mismatch "+key)
                found[key]=obj
            elif obj and all(isinstance(x,list) for x in obj):
                for n,val in enumerate(obj):visit(val,path+[str(n)])
            elif any(x in ("D24","D32") for x in tokens):
                raise ValueError("malformed anchor")
    visit(data,[])
    check(len(expected)==36 and set(found)==set(expected),"incomplete anchor set")
    return len(found)


def grades(rows,truth):
    check(set(rows)==set(truth),"label coverage")
    result={}
    for key,r in rows.items():
        if r["status"]=="error":
            result[key]="F"
        else:
            check(r["status"]=="ok" and r["prediction"] in (*ANS,"hold"),"unknown outcome")
            result[key]="H" if r["prediction"]=="hold" else "C" if truth[key]==r["prediction"] else "W"
    return result


def summary(results):
    if results is None:return None
    seq=list(results)
    check(len(seq)==6 and set(seq)<=set("CWHF"),"exclusive classes")
    c,w,h,f=(seq.count(x) for x in "CWHF")
    return dict(C=c,W=w,H=h,F=f,accuracy=c/6 if f<6 else None,
                coverage=(c+w)/6 if f<6 else None,precision=c/(c+w) if c+w else None,
                completion=(6-f)/6 if f<6 else None)


def changes(left,right):
    check(set(left)==set(right),"transition pairs")
    pairs={k:left[k]+"->"+right[k] for k in left}
    return dict(counts={a+"->"+b:sum(x==a+"->"+b for x in pairs.values()) for a,b in product("CWH",repeat=2)},
                changed={k:x for k,x in pairs.items() if "F" not in x and left[k]!=right[k]},
                failures={k:x for k,x in pairs.items() if "F" in x})


def label_maps(data,ids):
    check(len(ids)==6,"six cases")
    def normalize(obj):
        check(isinstance(obj,dict),"labels object")
        if set(obj)<=set(TRACKS.values()):return {p:obj.get(p,{}) for p in TRACKS.values()}
        check(set(obj)<=ids and all(isinstance(r,dict) and set(r)<=set(TRACKS.values()) for r in obj.values()),
              "label keys")
        return {p:{i:r[p] for i,r in obj.items() if p in r} for p in TRACKS.values()}
    main=normalize(data["primary"])
    edits=normalize(data["alternate_overrides"])
    alt={}
    for p in main:
        check(set(main[p])==ids and set(edits[p])<=ids and set(main[p].values())<=set(ANS)
              and set(edits[p].values())<=set(ANS),"invalid label or override")
        alt[p]={**main[p],**edits[p]}
        check(list(alt[p].values()).count("include")==3,"alternate not balanced")
    return {"primary":main,"alternate":alt}


def comparisons():
    for a,n in product(ARMS,range(3)):
        yield f"N0/{a}/{n}",f"N1/{a}/{n}"
    for t,n in product(TRACKS,range(3)):
        yield f"{t}/G0/{n}",f"{t}/G1/{n}"
    for t,a in product(TRACKS,ARMS):
        for left,right in [(0,1),(1,2),(0,2)]:
            yield f"{t}/{a}/{left}",f"{t}/{a}/{right}"


def metrics(trials,labels,prediction_hash):
    check(set(trials)==set(conditions()),"trial coverage")
    result={}
    for mode,truth in label_maps(labels,set(next(iter(trials.values())))).items():
        detail={k:grades(rows,truth[TRACKS[k.split("/")[0]]]) for k,rows in trials.items()}
        table={k:summary(x.values()) for k,x in detail.items()}
        for k,t in table.items():
            values=list(detail[k].values())
            c=sum(x=="C" for x in values)
            n=sum(x in ("C","W") for x in values)
            done=sum(x!="F" for x in values)
            check(sum(t[x] for x in "CWHF")==6 and t["precision"]==(c/n if n else None) and
                  t["accuracy"]==(c/6 if done else None) and t["coverage"]==(n/6 if done else None)
                  and t["completion"]==(done/6 if done else None),"accounting")
        constants={p:{ans:summary(grades({i:dict(status="ok",prediction=ans) for i in g},g).values())
                      for ans in (*ANS,"hold")} for p,g in truth.items()}
        result[mode]=dict(prediction_hash=prediction_hash,trials=table,detail=detail,constants=constants,
                          changes={x+"=>"+y:changes(detail[x],detail[y]) for x,y in comparisons()})
    check(result["primary"]["prediction_hash"]==result["alternate"]["prediction_hash"],"prediction drift")
    return result
