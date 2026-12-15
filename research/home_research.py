"""Read-only checks for DM-HOME reports and synthetic typed snapshots."""
import argparse
from pathlib import Path
import re
import sys
import json
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from case_control_4d import atomic
from home_record import OUT,verify,ROOT,hashed
from phase4_io import read,check,digest
import home_store as db
import home_model as model

STAGES=("4E-1","4E-2","4D-supplement","4E-3","5A","5B","5C","6A","6B","6C")
SNAPSHOTS=OUT/"snapshots"


def controls():
    result={}
    for stage in STAGES:
        folder=OUT/stage/"run01"
        gate=verify(folder)
        for name,pin in read(folder/"manifest.json")["files"].items():
            check((ROOT/name).resolve().is_relative_to(ROOT) and hashed(ROOT/name)==pin,"program drift")
        result[stage]=dict(gate_sha256=gate,checks=read(folder/"tests.json")["passed"],
                           status=read(folder/"gate.json")["status"])
    return result


def save(profile,cid):
    check(re.fullmatch("[a-zA-Z0-9_-]{1,48}",profile) and
          (db.BASE/profile/"synthetic.sqlite3").is_file(),"run the synthetic demo first")
    with db.session(profile) as c:
        book=db.source(c,cid)
        data=c.execute("select data from docs where id=?",(cid,)).fetchone()[0]
        state,_=db.knowledge(c)
        graph=model.build(data,state)
        check(model.reproduce(graph)==db.inspect(book,state),"conversion mismatch")
    check(SNAPSHOTS.resolve()==SNAPSHOTS,"redirected output")
    SNAPSHOTS.mkdir(exist_ok=True,parents=True)
    key=digest(graph)
    atomic(SNAPSHOTS,key+".json",graph)
    return dict(snapshot=key,decision=graph["root"],version=digest(state))


def load(key):
    check(re.fullmatch("[a-f0-9]{64}",key),"snapshot ID")
    path=SNAPSHOTS/(key+".json")
    check(path.resolve()==path,"redirected snapshot")
    graph=read(path)
    check(digest(graph)==key,"snapshot changed")
    model.materialize(graph)
    return graph


def main():
    cli=argparse.ArgumentParser()
    commands=cli.add_subparsers(dest="command",required=True)
    commands.add_parser("verify")
    save_cmd=commands.add_parser("snapshot")
    save_cmd.add_argument("cid",choices=db.CATALOG)
    save_cmd.add_argument("--profile",default="practice")
    commands.add_parser("trace").add_argument("key")
    diff=commands.add_parser("diff")
    diff.add_argument("before")
    diff.add_argument("after")
    args=cli.parse_args()
    if args.command=="verify":
        result=controls()
    elif args.command=="snapshot":
        result=save(args.profile,args.cid)
    elif args.command=="trace":
        graph=load(args.key)
        result=dict(dependencies=sorted(model.dependencies(graph,graph["root"])),
                    restored=model.reproduce(graph))
    else:
        result=model.diff(load(args.before),load(args.after))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
