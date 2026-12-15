"""3H: bounded predicate trees, immutable proposals and evidence snapshots."""
from discovery_trial import decode, require, text
from expansion import digest

DENY = dict(can_publish=False,can_decide=False)
FAILED = ("generation_error","syntax_error","invalid_all")


def allowed(row,parent):
    return (row["scope"]["parent"]==parent and row["status"]=="hypothesis_gap"
            and row["remaining"]==[])


def validate(expr,symbols):
    count = 0
    def visit(node,depth):
        nonlocal count
        count += 1
        require(depth<=6 and count<=31,"expression limit")
        require(isinstance(node,list) and node and text(node[0]),"expected operator array")
        op,*args = node
        if op=="has":
            require(len(args)==1 and text(args[0]) and args[0] in symbols,"invalid symbol")
        elif op=="size":
            require(len(args)==2 and args[0] in ("eq","le","ge") and
                    type(args[1]) is int and 0<=args[1]<=6,"invalid size")
        else:
            require(op in ("all","any","not"),"unknown operator")
            require(len(args)==1 if op=="not" else 2<=len(args)<=6,"invalid arity")
            for sub in args:
                visit(sub,depth+1)
    visit(expr,1)


def vote(expr,methods):
    """Inputs are explicitly enumerated sets. Only validated formulas may be run."""
    require(isinstance(methods,list) and all(map(text,methods)) and
            len(set(methods))==len(methods),"missing or duplicate method")
    def test(node):
        op,*args = node
        if op=="has":
            return args[0] in methods
        if op=="size":
            cmp,n = args
            size = len(methods)
            return {"eq":size==n,"ge":size>=n,"le":size<=n}[cmp]
        if op=="not":
            return not test(args[0])
        require(op in ("any","all"),"unknown operator")
        return (all if op=="all" else any)(test(child) for child in args)
    return "include" if test(expr) else "exclude"


def consensus(expressions,methods):
    votes = {vote(x,methods) for x in expressions}
    return next(iter(votes)) if len(votes)==1 else "hold"


def collect(event,key,parent,symbols,source):
    batch = dict(key=key,parent=parent,source=source,valid=[],invalid=[],raw=None,**DENY)
    if event.get("error") or event.get("finish")!="stop":
        return dict(batch,state="generation_error",error=event.get("error") or "unfinished")
    try:
        obj = decode(event["body"])
        rows = obj.get("proposals")
        require(set(obj)=={"proposals"} and isinstance(rows,list) and len(rows)<=4,"bad envelope")
    except (ValueError,KeyError,RecursionError,TypeError) as exc:
        return dict(batch,state="syntax_error",error=str(exc))
    for i,row in enumerate(rows,1):
        try:
            require(isinstance(row,dict) and set(row)=={"rule","when","falsifier"},"bad fields")
            require(text(row["rule"]) and text(row["falsifier"]),"missing text")
            validate(row["when"],symbols)
        except (ValueError,TypeError) as exc:
            batch["invalid"].append(dict(index=i,reason=str(exc),original=row))
        else:
            batch["valid"].append(dict(row,index=i,id=f"P{i:02}",
                                       uid=digest([parent,key,source,i,row])))
    state = "empty" if not rows else "ok" if batch["valid"] else "invalid_all"
    return dict(batch,raw=len(rows),state=state)


def revision(batch,records,used,stage,previous=None,withdraw=None):
    ids = [r["id"] for r in records]
    require(len(set(ids))==len(ids) and set(used)<=set(ids),"invalid evidence ids")
    require(withdraw is None or (previous and withdraw in ids),"invalid withdrawal")
    active = [r for r in records if r["id"]!=withdraw]
    contradictory = {}
    for r in active:
        require(r["answer"] in ("include","exclude"),"unverified answer")
        key = tuple(sorted(r["methods"]))
        require(contradictory.setdefault(key,r["answer"])==r["answer"],"contradictory evidence")
    first,groups,survivors = {},{},[]
    for row in batch["valid"]:
        vector = tuple(vote(row["when"],r["methods"]) for r in active)
        groups.setdefault(vector,[]).append(row["id"])
        for v,r in zip(vector,active):
            if v!=r["answer"]:
                first[row["id"]] = dict(evidence=r["id"],prediction=v,answer=r["answer"])
                break
        else:
            survivors.append(row["id"])
    if withdraw in used:
        status,survivors = "invalidated",[]
    elif batch["state"] in FAILED:
        status = "error"
    else:
        status = "hypothesis_gap" if not survivors else "candidate_only" if len(survivors)==1 else "investigating"
    body = dict(key=batch["key"],parent=batch["parent"],batch=digest(batch),previous=previous,
                stage=stage,records=active,generated_from=used,withdrawn=withdraw,status=status,
                remaining=survivors,first_rejection=first,
                equivalent=[dict(vector=list(v),ids=g) for v,g in groups.items()],**DENY)
    return dict(body,head=digest(body))


def check_current(snapshot,batch,key,parent,head):
    require(snapshot["key"]==batch["key"]==key and snapshot["parent"]==batch["parent"]==parent
            and snapshot["batch"]==digest(batch) and snapshot["status"] not in ("invalidated","error")
            and snapshot["head"]==head==digest({k:v for k,v in snapshot.items() if k!="head"}),
            "revoked, foreign or altered snapshot")
    return [r["when"] for r in batch["valid"] if r["id"] in snapshot["remaining"]]
