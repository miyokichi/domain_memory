"""6B sandbox lab. A candidate is a closed data patch, never executable code."""
from phase4_io import FLAGS,check,canonical,digest,isolated as isolated_worker
from home_skill_copy import KEYS

BASE=dict.fromkeys(KEYS,False)
OPTIONS={"missed_mark":"excel","missing_instruction":"evidence","invalid_json":"format",
         "repeat":"repeat","unknown_unit":"unit","stale_revision":"revision"}


def row(mark,value,note,unit="nm",fenced=False):
    msg=canonical(dict(quote=note)).decode()
    if fenced:
        msg=chr(96)*3+"json\n"+msg+"\n"+chr(96)*3
    return dict(mark=mark,value=value,note=note,unit=unit,response=msg)


def sample(key,rows,revision="1",mark="Y"):
    return dict(id=key,mark=mark,requested="1",revision=revision,rows=rows)


def known():
    good=row("Y","201","bottom")
    return [sample("layout",[row("X","170","top"),good]),sample("missing",[row("Y","210","")]),
            sample("wrapped",[row("Y","202","bottom",fenced=True)]),
            sample("unit",[row("Y","200","bottom","unknown")]),sample("revision",[good],"0")]


def isolated(config,example):
    check(set(config)==set(KEYS) and all(type(x) is bool for x in config.values()),"capability change")
    result=isolated_worker("home_skill_copy",["home_skill_copy.py"],dict(config=config,example=example))
    check(set(result["reads"])=={"phase4_io.py","home_skill_copy.py","input.json"},"unexpected read")
    return result["output"]


def incidents():
    findings=[]
    for ex in known():
        out=isolated(BASE,ex)
        def record(why):
            findings.append(dict(failure_reason=why,case=ex["id"],evidence=digest(out)))
        if ex["rows"][0]["mark"]!=ex["mark"] and out["answer"]:
            record("missed_mark")
        if out["error"]=="missing" and not out["questions"]:
            record("missing_instruction")
        if out["calls"]>1:
            record("repeat")
        if out["error"]=="invalid_output":
            record("invalid_json")
        if out["answer"] and ex["rows"][0]["unit"] not in ("nm","µm"):
            record("unknown_unit")
        if out["answer"] and ex["revision"]!=ex["requested"]:
            record("stale_revision")
    return findings


def propose(events):
    keys=sorted({OPTIONS[e["failure_reason"]] for e in events if e["failure_reason"] in OPTIONS})
    if not keys:
        return None
    check(all(e.get("evidence") and e.get("case") for e in events),"unsubstantiated")
    patch=dict(FLAGS,before=dict(BASE),after=dict(BASE,**dict.fromkeys(keys,True)),events=events,
               diff={k:[False,True] for k in keys},risk="extra holds on missing evidence",
               goal="reduce unsupported assertions and redundant reads",tests=sorted({e["case"] for e in events}),
               permissions=[],installed=False)
    return dict(patch,version=digest(patch))


def revoke(patch):
    check(digest({k:v for k,v in patch.items() if k!="version"})==patch["version"],"patch identity")
    check(patch["before"]==BASE and patch["permissions"]==[],"unsafe restore")
    return dict(BASE)
