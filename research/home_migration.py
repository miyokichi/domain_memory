"""5C. A hand-designed projection language for small relation counterexamples."""
from home_model import node,validate
from home_structure import propose,revert
from case_decision_4d import quantity
from resume_case import decimal_str
from phase4_io import FLAGS,check,digest

OLD=[("P","via",[("via","B","7"),("via","T","11")]),
     ("P","via",[("other","B","2"),("via","B","9")]),
     ("U","via",[("via","B","7"),("via","T","13")]),
     ("diff","via",[("via","T","11"),("via","B","7")]),
     ("reference","pad",[("pad","T","55")])]


def candidates():
    k="concept:CD"
    concept=node(k,dict(unit="nm",role="実測"),"lab","synthetic:5C","2026-12-01","2026-12-15")
    g=dict(FLAGS,root=k,nodes={k:concept},scope="lab",recorded_at=concept["recorded_at"])
    plans=[
        ("ADD_ATTRIBUTE",dict(key="attr:position",data=dict(values=["B","T"]),depends=[k])),
        ("ADD_RELATION",dict(key="rel:target",data=dict(kind="measured_for"),depends=[k,"attr:position"])),
        ("SPLIT_CONCEPT",dict(key=k,parts=["concept:U","concept:P"])),
        ("ADD_RELATION",dict(key="rel:delta",data=dict(kind="difference",order=["T","B"]),
                             depends=["rel:target","concept:U","concept:P"]))]
    result=[]
    for (op,args),case in zip(plans,OLD):
        branch=propose(g,op,args,"synthetic structural ambiguity",[case])
        result.append(branch)
        g=branch["after"]
    return result


def read(g,case):
    validate(g)
    nodes=g["nodes"]
    purpose,target,points=case
    if purpose=="reference":
        return points[0][2] if len(points)==1 else None
    if "attr:position" not in nodes or purpose not in ("P","U","diff"):
        return None
    if purpose=="U" and "concept:U" not in nodes:
        return None
    if purpose=="diff" and "rel:delta" not in nodes:
        return None
    if "rel:target" in nodes:
        points=[p for p in points if p[0]==target]
    order=nodes["rel:delta"]["data"]["order"] if purpose=="diff" else ["T" if purpose=="U" else "B"]
    numbers=[]
    for side in order:
        matches=[quantity(v,"nm") for _,position,v in points if position==side]
        if len(matches)!=1 or matches[0] is None:
            return None
        numbers.extend(matches)
    return decimal_str(numbers[0] if len(numbers)==1 else numbers[0]-numbers[1])


def exercise():
    branches=candidates()
    original=branches[0]["before"]
    def run(g):
        return [read(g,c) for c in OLD]
    history={"old":run(original)}
    for name,branch in zip(["position","target","split","delta"],branches):
        history[name]=run(branch["after"])
    current=branches[-1]["after"]
    for branch in reversed(branches[1:]):
        check(digest(current)==branch["inverse"]["expected"],"wrong withdrawal parent")
        current=revert(branch)
    try:
        propose(original,"ADD_RELATION",dict(key="rel:bad",data={},depends=["missing"]),"invalid",OLD)
    except ValueError:
        failed=run(original)
    else:
        raise AssertionError("migration accepted invalid references")
    return dict(history=history,withdrawn=run(current),failed_migration=failed,origin="hand_designed",
                branch_ids=[b["id"] for b in branches],autonomous_score=None)
