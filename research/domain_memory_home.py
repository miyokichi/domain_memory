"""Home console. Only the interactive console can submit changes."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import home_store as db
from home_advisor import MODEL
from phase4_io import FLAGS, check


def arguments():
    parser=argparse.ArgumentParser(description="Domain Memory 合成専用",allow_abbrev=False)
    parser.add_argument("--profile",default="practice")
    parser.add_argument("--json",action="store_true")
    sub=parser.add_subparsers(dest="action")
    for name in ("demo","knowledge","impact","history"):
        sub.add_parser(name)
    sub.add_parser("restore").add_argument("index",type=int)
    sub.add_parser("register").add_argument("ids",nargs="+",choices=db.CATALOG)
    sub.add_parser("source").add_argument("cid",choices=db.CATALOG)
    for name in ("ask","compare"):
        ask=sub.add_parser(name)
        ask.add_argument("request")
        ask.add_argument("--agent",choices=("off","mock",MODEL),default="off")
    for name in ("confirm","correct","revoke","revise"):
        cmd=sub.add_parser(name)
        cmd.add_argument("target",help="規定範囲または確認ID")
        if name!="revoke":
            cmd.add_argument("value",help="B/T/M/BM または改訂下限nm")
    return parser.parse_args()


def execute(c,a):
    if a.action in (None,"demo"):
        db.register(c,db.CATALOG)
        return db.answer(c,"A01の根拠付き判定")
    if a.action=="register":
        return db.register(c,a.ids)
    if a.action in ("ask","compare"):
        return db.answer(c,a.request,a.agent,2 if a.action=="compare" else 1)
    if a.action=="source":
        return db.source(c,a.cid)
    if a.action=="history":
        return db.history(c)
    if a.action=="restore":
        return db.history(c,a.index)
    state,impact=db.knowledge(c)
    if a.action=="knowledge":
        return state
    if a.action=="impact":
        return impact
    check(sys.stdin.isatty() and sys.stderr.isatty(),"human terminal required")
    args=(a.action,a.target,getattr(a,"value",None))
    _,events=db.plan(state,*args)
    print("合成DBの変更案",json.dumps(events,ensure_ascii=False),file=sys.stderr)
    print("反映する場合は 確認 と入力してください",file=sys.stderr)
    check(input().strip()=="確認","cancelled")
    return db.change(c,*args)


def render(data,action):
    if not isinstance(data,dict) or "decision" not in data:
        print(json.dumps(data,ensure_ascii=False,indent=2))
        return
    row=data["decision"]
    book=row["source_refs"]
    print("過去記録" if action=="restore" else "合成判定",data["history_id"],row["case_id"],
          row["scope"],"版",book["source_revision"] or "不明","知識",row["knowledge_stage"])
    if row["numeric"]:
        print(row["numeric"]["result"],row["selected_cell"],row["measurement_nm"],"nm",
              "下限",row["limit_nm"],"nm","余裕",row["numeric"]["margin_nm"],"nm")
        print("規定",", ".join(row["rule_refs"]))
    else:
        print("UNKNOWN",row["hold_reason"],data["question"])
    for m in book["measurements"]:
        for n in m["notes"]:
            print(m["cell"],n["cell"],n["quote"])
    if data["agent"]:
        log=data["agent"]
        print("Agent.run",log.get("status"),"照合",log["verified"],"推論",log.get("requests"))
        if not log["verified"]:
            print("上記は決定論的判定のみ。エージェントの回答は採用していません。")
    print("合成専用・公開不可")


def main():
    args=arguments()
    try:
        with db.session(args.profile) as conn:
            data=execute(conn,args)
        if args.json:
            print(json.dumps(dict(FLAGS,data=data),ensure_ascii=False,allow_nan=False))
        elif args.action=="compare":
            for result in data:
                render(result,args.action)
        else:
            render(data,args.action)
        first=data[0] if args.action=="compare" else data
        if args.action in ("ask","compare") and first["agent"] and not first["agent"]["verified"]:
            return 2
        return 0
    except (ValueError,sqlite3.Error,OSError,EOFError) as exc:
        print("操作を中止しました",str(exc),file=sys.stderr)
        return 1

if __name__=="__main__":
    sys.exit(main())
