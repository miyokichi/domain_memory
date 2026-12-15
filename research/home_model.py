"""Lossless typed projection of a synthetic workbook and a confirmed 4D state."""
import base64
from copy import deepcopy
from case_sources_4d import observe
from case_scope_4d import scope_of,expand
from case_decision_4d import quantity
from home_store import inspect,now
from phase4_io import check,digest,FLAGS

TYPES=set("Concept Attribute Relation Observation Constraint Rule Evidence Decision Dependency Scope".split())
PREFIX=dict(concept="Concept",attr="Attribute",rel="Relation",obs="Observation",limit="Constraint",
            rule="Rule",source="Evidence",decision="Decision",dep="Dependency",scope="Scope")


def node(key,data,scope,origin,effective,recorded,depends=()):
    obj=dict(id=key,type=PREFIX[key.split(":")[0]],scope=scope,source=origin,
             valid_from=effective,valid_until=None,depends=sorted(set(depends)),data=deepcopy(data))
    return dict(obj,version=digest(obj),recorded_at=recorded)


def build(data,state,recorded=None):
    instant=recorded or now()
    book=observe(data)
    result=inspect(book,state)
    scope=scope_of(book)[0]
    sid=book["source_id"]
    src="source:"+sid
    nodes={}
    def add(key,value,requires=(),origin="DM-4D-1.0",area=scope):
        check(key not in nodes,"duplicate ID")
        nodes[key]=node(key,value,area,origin,book["effective_date"],instant,requires)
    add("concept:CD",dict(item="CD",role="実測",unit="nm"))
    for name,values in [("position",["T","B"]),("statistic",["A","M"])]:
        add("attr:"+name,dict(values=values),["concept:CD"])
    add(src,dict(xlsx=base64.b64encode(data).decode(),sha256=book["source_sha256"]),origin=book["source_sha256"])
    links=[]
    for measurement in book["measurements"]:
        suffix=sid+":"+measurement["key"]["mark"]
        add("obs:"+suffix,measurement,[src,"concept:CD"],book["source_sha256"])
        add("rel:"+suffix,dict(kind="measured_at",target="Via"),["obs:"+suffix,"attr:position","attr:statistic"],src)
        links.append("rel:"+suffix)
    rest={k:v for k,v in state.items() if k not in ("rules","limits")}
    rest["rule_order"]=[r["event_id"] for r in state["rules"]]
    add("scope:"+scope,rest,origin=digest(state))
    for rule in state["rules"]:
        refs=["concept:CD",*["rule:"+ref for ref in rule["requires"]]]
        if rule["source"]!=rule["event_id"]:
            refs.append("rule:"+rule["source"])
        add("rule:"+rule["event_id"],rule,refs,rule["source"],rule["scope"])
        if scope in expand(rule["scope"]):
            links.append("rule:"+rule["event_id"])
    for key,limit in state["limits"].items():
        add("limit:"+key,limit,["concept:CD"],limit["rule_id"],key)
    add("dep:"+sid,result["support_sets"],[*links,src,"scope:"+scope,"limit:"+scope],digest(state))
    root="decision:"+sid
    add(root,result,["dep:"+sid],digest(state))
    return dict(FLAGS,root=root,nodes=nodes,scope=scope,source=src,recorded_at=instant)


def dependencies(graph,key):
    done=set()
    def visit(k,active):
        check(k in graph["nodes"] and k not in active,"cycle or missing reference")
        if k not in done:
            for other in graph["nodes"][k]["depends"]:
                visit(other,active|{k})
            done.add(k)
    visit(key,set())
    return done


def validate(graph):
    nodes=graph["nodes"]
    check(graph["root"] in nodes,"root")
    for k,n in nodes.items():
        check(n["id"]==k and n["type"] in TYPES and PREFIX.get(k.partition(":")[0])==n["type"],"type mismatch")
        dependencies(graph,k)
        if n["type"]=="Observation":
            check(quantity(n["data"]["value"],n["data"]["unit"]) is not None,"unit")
        check(n["version"]==digest({f:v for f,v in n.items() if f not in ("version","recorded_at")}),"node drift")


def materialize(graph):
    validate(graph)
    nodes=graph["nodes"]
    state=deepcopy(nodes["scope:"+graph["scope"]]["data"])
    state["rules"]=[nodes["rule:"+i]["data"] for i in state.pop("rule_order")]
    state["limits"]={k.partition(":")[2]:n["data"] for k,n in nodes.items() if n["type"]=="Constraint"}
    data=base64.b64decode(nodes[graph["source"]]["data"]["xlsx"],validate=True)
    check(graph==build(data,state,graph["recorded_at"]),"not a faithful projection")
    return data,state


def reproduce(graph):
    data,state=materialize(graph)
    return inspect(observe(data),state)


def diff(before,after):
    for g in (before,after):
        validate(g)
    a,b=before["nodes"],after["nodes"]
    return dict(added=sorted(b.keys()-a.keys()),removed=sorted(a.keys()-b.keys()),
                changed=sorted(k for k in a.keys()&b.keys() if a[k]["version"]!=b[k]["version"]))
