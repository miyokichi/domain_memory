"""5B. Deterministic, reversible branches, never installed by the home store."""
from copy import deepcopy
from home_model import validate,dependencies,diff,node
from case_scope_4d import expand,rule
from phase4_io import check,FLAGS,digest


def suggest(reason):
    return {"missing_attribute":"ADD_ATTRIBUTE","representation_collision":"SPLIT_CONCEPT",
            "common_counterexample":"ADD_RELATION","scope_too_wide":"REFINE_SCOPE"}.get(reason)


def propose(graph,op,args,reason,counterexamples):
    validate(graph)
    check(reason.strip() and counterexamples,"unsupported change")
    after=deepcopy(graph)
    nodes=after["nodes"]
    k=args["key"]
    origin=digest([reason,counterexamples])
    base=nodes[graph["root"]]
    def add(key,data,deps):
        check(key not in nodes and deps and set(deps)<=nodes.keys(),"unbound addition")
        nodes[key]=node(key,data,graph["scope"],origin,base["valid_from"],graph["recorded_at"],deps)
    if op in ("ADD_ATTRIBUTE","ADD_RELATION"):
        check(k.startswith("attr:" if op=="ADD_ATTRIBUTE" else "rel:"),"operation type")
        add(k,args["data"],args["depends"])
    elif op in ("SPLIT_CONCEPT","MERGE_CONCEPT"):
        parts=args["parts"]
        check(nodes[k]["type"]=="Concept" and len(set(parts))>=2,"split target")
        for part in parts:
            check(part.startswith("concept:"),"concept ID")
            if op=="SPLIT_CONCEPT":
                add(part,dict(parent=k,variant=part.split(":")[1]),[k])
            else:
                check(nodes[part]["data"].get("parent")==k,"unrelated merge")
                del nodes[part]
    else:
        prior=nodes[k]
        scope=prior["scope"]
        data=deepcopy(prior["data"])
        if op=="REFINE_SCOPE":
            check(prior["type"]=="Rule" and set(expand(args["scope"]))<set(expand(scope)),"scope expansion")
            scope=data["scope"]=args["scope"]
            rule(data["event_id"],scope,data["selector"])
        elif op=="REPLACE_RULE":
            check(prior["type"]=="Rule" and args["selector"]!=data["selector"],"rule")
            rule(data["event_id"],scope,args["selector"])
            data["selector"]=args["selector"]
        else:
            check(op=="DEPRECATE" and not data.get("deprecated"),"unknown operation")
            data["deprecated"]=True
        nodes[k]=node(k,data,scope,origin,prior["valid_from"],prior["recorded_at"],prior["depends"])
    validate(after)
    delta=diff(graph,after)
    changed=set(delta["changed"]+delta["added"]+delta["removed"])
    impacted=sorted({key for g in (graph,after) for key in g["nodes"] if dependencies(g,key)&changed})
    body=dict(FLAGS,approved=False,before=deepcopy(graph),after=after,op=op,reason=reason,
              counterexamples=counterexamples,impacted=impacted,diff=delta,
              migration=dict(mode="shadow_copy",input=digest(graph),changes=deepcopy(args)),
              inverse=dict(operation="RESTORE_SNAPSHOT",expected=digest(after),target=digest(graph)))
    return dict(body,id=digest(body))


def generate(graph,finding,args,examples):
    operation=suggest(finding)
    if operation is None:
        return None
    return propose(graph,operation,args,finding,examples)


def revert(proposal):
    check(digest({k:v for k,v in proposal.items() if k!="id"})==proposal["id"],"changed branch")
    check(digest(proposal["after"])==proposal["inverse"]["expected"] and
          digest(proposal["before"])==proposal["inverse"]["target"],"invalid inverse")
    return deepcopy(proposal["before"])
