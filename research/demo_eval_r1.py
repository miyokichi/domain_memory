"""Build the public MINI examples and exercise the sealed CLI. No evaluator data."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from phase4_io import canonical,hashed,reduced_env,check
from test_eval_r1 import book,event


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--program-sha256",required=True)
    parser.add_argument("--number",type=int,default=1)
    args=parser.parse_args()
    check(1<=args.number<=999,"development number")
    run=f"dev{args.number:02}"
    inbox=ROOT/"eval_r1_input"/run
    check(inbox.resolve()==inbox,"demo directory")
    inbox.mkdir(parents=True)
    def invoke(op,*options):
        result=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","home_eval_r1.py",op,
                               "--program-sha256",args.program_sha256,"--run",run,*options],
                               cwd=ROOT,env=reduced_env(ROOT),capture_output=True,timeout=90)
        check(result.returncode==0,"development CLI failed at "+op)
        return json.loads(result.stdout)
    def supply(name,data):
        path=inbox/name
        with path.open("xb") as f:
            f.write(data)
        return ["--input",name,"--sha256",hashed(path)]
    def ask(cid,uid):
        rows=invoke("predict","--case",cid,"--id",uid,"--session","lab-"+uid)
        print(uid,*[r["decision"]+("/"+r["reason"] if r["reason"] else "") for r in rows])
    def disclose(record):
        invoke("event",*supply(record["event"]["event_id"]+".json",canonical(record)+b"\n"))
        head=invoke("snapshot")["head"]
        check(invoke("restore","--head",head)["head"]==head,"restore")

    invoke("init")
    invoke("register","--case","MINI",*supply("mini.xlsx",book()))
    ask("MINI","u1")
    disclose(event("R1",scope="PBN1",selector="B"))
    ask("MINI","u2")
    disclose(event("R2",kind="limit",scope="PBN1",new_rule_id="L2",replaces="L1",limit_nm="201"))
    ask("MINI","u3")
    disclose(event("R3",kind="revoke",target_event_id="R1"))
    ask("MINI","u4")
    for i,(cid,data) in enumerate([("PASS",book("PASS","PAN1","205","nm")),
                                  ("CLASH",book("CLASH","PAN1",issue="conflict")),
                                  ("BROKEN",b"public broken fixture")],5):
        invoke("register","--case",cid,*supply(cid+".xlsx",data))
        ask(cid,"u"+str(i))
    seal=invoke("finish")
    print(invoke("verify","--seal-sha256",seal["seal"]))


if __name__=="__main__":
    main()
