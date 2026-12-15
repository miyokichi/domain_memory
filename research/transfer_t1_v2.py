"""T1 controller. No access to the contents of the designated transfer file."""
import argparse
from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parent
if sha256((ROOT/"phase4_io.py").read_bytes()).hexdigest()!="c507c5670994beba2f1c8f459d9e1e39d8ded30e05827c040d32c89e88a81f03":
    raise ValueError("I/O dependency changed")
if sys.flags.isolated:sys.path.insert(0,str(ROOT))
from phase4_io import (FLAGS,check,digest,hashed,location,parse,read,reduced_env,store,verify)

FIT="bc88219cf4dea5c88b52bc007f9a9e63a90507a43e9ad9d9c8cefc7e6ea6a67b"
CODE=("transfer_t1_v2.py","transfer_projection_v2.py","phase4_io.py")
PROGRAM="t1_program_seal_v2.json"
PREVIOUS="1f0a0f9a99da090f7950215150545d2eb4a67620fd4495db1a4d23fd801c00b4"
OUTPUT=("predictions.json","t1_audit.json","prediction_seal.json")
W=location("v04c","run01")


def validate_path(name):
    # Reject UNC, drives outside this tree, alternate streams and link traversal
    # before resolving or opening a user-selected path.
    value=str(name)
    check(not value.startswith(("/","\\")) and ".." not in Path(value).parts,"nonlocal path")
    path=Path(value)
    if path.is_absolute():
        check(path.is_relative_to(ROOT),"outside project")
        path=path.relative_to(ROOT)
    check(len(path.parts)==3 and path.parts[0]=="v04c_start"
          and path.parts[1] in ("transfer","final","t1")
          and re.fullmatch(r"[\w.-]+\.json",path.name) and not path.name.startswith("."),"transfer path")
    src=ROOT
    for part in path.parts:
        src=src/part
        st=src.lstat()
        check(not stat.S_ISLNK(st.st_mode) and not getattr(st,"st_file_attributes",0)&1024,"link")
    check(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and src.resolve()==src,"unsafe path")
    return src


def verify_fit(w):
    check(hashed(w/"fit_seal.json")==FIT,"unrecognized fit")
    s=verify(w,"fit_seal.json")
    check(s["digest"]==digest({k:v for k,v in s.items() if k!="digest"}) and
          s["run"]==w.name and s["fit_sealed"] and s["search_exited"] and s["next_block"]=="T1"
          and not s["experiment_complete"] and not s["scoring_released"],"fit stage")
    check(all(hashed(w/k)==h for k,h in s["previous_files"].items()),"ancestor drift")
    replay=read(w/"fit_replay.json")
    check(replay["identical"] and replay["exited"]==2 and
          all(s["files"][k]==h for k,h in replay["hashes"].items()),"fit replay")
    for k,h in read(w/"manifest.json")["public"].items():
        check(hashed(ROOT/"v04c_start/inputs"/(k+".json"))==h,"protocol drift")


def node_ok(node):
    check(node["snapshot_id"]==digest({k:v for k,v in node.items() if k!="snapshot_id"})
          and all(node.get(k)==v for k,v in FLAGS.items()),"invalid snapshot")


def build_basis(w):
    verify_fit(w)
    p=read(ROOT/"v04c_start/inputs/protocol.json")
    known=p["known"]
    other=p["domains"]["D32"]
    domain=list(product([0,1],[0,1],[0,1],other))
    check(len(domain)==32 and other==[0,1,2,3] and p["projection"]=="unanimity_otherwise_hold","feature order")
    blocked={i for i,x in enumerate(domain) if x[-1] in p["domains"]["D24"]}
    dx=read(ROOT/"v04c_start/inputs/diagnostic.json")
    probes=read(ROOT/"v04c_start/inputs/questions.json")["items"]
    check(len(blocked)==24 and [q["id"] for q in probes]==p["order_of_release"],"exclusion sources")
    for row in [dx,*probes]:
        ms=set(row["methods"])
        x=tuple(int(s in ms) for s in known)+(len(ms-set(known)),)
        blocked.add(domain.index(x))
    check(len(blocked)==26,"excluded features")
    def items(name):return read(w/(name+".json"))["items"]
    pools=items("pools")
    h=read(w/"history.json")
    states=h["items"]
    branches=items("withdrawals")
    before=[items("before_"+k) for k in p["order_of_release"]]
    after=[items("after_"+k) for k in p["order_of_release"]]
    expected={t["id"]+"/"+arm for t in p["tracks"] for arm in p["arms"]}
    check(set(pools)==expected==set(h["main_heads"]) and len(states)==27 and len(branches)==21,"coverage")
    snapshots={}
    for series in sorted(expected):
        seed=pools[series]["input"]
        c,scope=seed["large"],seed["scope"]
        check(c["known_symbols"]==known and c["other_counts"]==other and c["domain"]=="D32"
              and series==seed["track"]["id"]+"/"+c["arm"],"series mismatch")
        parent=before[0][series]["parent"]["snapshot_id"]
        for n in p["budgets"]:
            key=series+"/"+str(n)
            node=states[key]
            node_ok(node)
            check(node["series"]==series and node["scope"]==scope and node["branch"]==str(n)
                  and node["grammar"]==digest(c) and node["parent"]==parent and node["cost_spent"]==n,
                  "snapshot lineage")
            if n:
                tx=after[n-1][series]
                check(tx["snapshot_id"]==node["transition"] and tx["live"]==sorted(node["vectors"])
                      and node["precommit"]==before[n-1][series]["snapshot_id"]
                      and tx["evidence_refs"]==node["evidence_refs"],"confirmation chain")
                rules=tx["rules"]
            else:
                rules=pools[series]["output"]["large"]["rules"]
            check(digest(rules)==node["rule_hash"] and all(re.fullmatch("[01]{32}",v) for v in rules),
                  "rule table")
            vectors={digest(dict(grammar=c,scope=scope,order=domain,vector=v)):v for v in rules}
            check(vectors==node["vectors"],"candidate identity")
            parent=node["snapshot_id"]
            snapshots[key]=dict(snapshot_id=parent,vectors=vectors)
        check(h["main_heads"][series]==parent,"head")
        operations=["R1","R2","RT"] if seed["track"]["teach"] else ["R1","R2"]
        for op in operations:
            branch=branches[series+"/"+op]
            node_ok(branch)
            ref={"R1":series+"/1","R2":series+"/0","RT":"N0/"+c["arm"]+"/2"}[op]
            check(all(branch[k]==states[ref][k] for k in ("vectors","evidence_refs","scope","rule_hash")),
                  "withdrawal drift")
    check(len(snapshots)==27 and len({r["snapshot_id"] for r in snapshots.values()})==27,"snapshot identities")
    return dict(FLAGS,fit=FIT,known=known,other=other,blocked=sorted(blocked),
                excluded_ids=sorted([dx["id"],*p["order_of_release"]]),snapshots=snapshots)


def program(basis):
    previous=W/"t1_program_seal.json"
    check(hashed(previous)==PREVIOUS,"original seal changed")
    old=read(previous)
    check(old["parent"]==FIT and old["basis"]==digest(basis)
          and all(hashed(ROOT/k)==v for k,v in old["code"].items())
          and hashed(ROOT/"tests/test_transfer_t1.py")==old["tests"],"original version changed")
    rec=dict(FLAGS,version=2,previous_program_sha256=PREVIOUS,stage="T1-ready",parent=FIT,run=W.name,
             code={k:hashed(ROOT/k) for k in CODE},tests=hashed(ROOT/"tests/test_transfer_t1_v2.py"),
             python=sys.version.split()[0],basis=digest(basis),snapshots=27,expected_inputs=6,expected_rows=162,
             allowed=["transfer_projection_v2.py","basis.json","designated input"],input_received=False,
             prediction_sealed=False,allowed_fields=["synthetic","items","schema (optional)","scope (optional string, ignored)"],
             row_fields=["id","methods","complete"])
    return dict(rec,digest=digest(rec))


def dispatch(basis,src,pin,tmp):
    check(re.fullmatch("[a-f0-9]{64}",pin),"invalid input hash")
    code=ROOT/"transfer_projection_v2.py"
    copy=tmp/code.name
    with copy.open("xb") as f:f.write(code.read_bytes())
    check(hashed(copy)==hashed(code),"worker mismatch")
    h=store(tmp/"basis.json",basis)
    proc=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",code.name,str(src),h,pin],
                        cwd=tmp,env=reduced_env(tmp),stdin=subprocess.DEVNULL,capture_output=True,timeout=60)
    check(proc.returncode==0 and not proc.stderr,"isolated worker failed")
    receipt=parse(proc.stdout)
    if receipt.get("status")!="ok":raise ValueError(receipt.get("code","worker_error"))
    check(receipt["reads"]==["basis","input"] and receipt["input_sha256"]==pin
          and receipt["basis_sha256"]==h and receipt["fit"]==basis["fit"] and receipt["overlaps"]==0
          and (receipt["rows"],receipt["snapshots"],receipt["inputs"])==(162,27,6)
          and receipt["output_sha256"]==hashed(tmp/"predictions.json"),"incomplete predictions")
    return receipt


def finish(tmp,w,receipt,fit,program_hash):
    check(not any((w/k).exists() for k in OUTPUT),"already fixed")
    check(receipt["output_sha256"]==hashed(tmp/OUTPUT[0]) and receipt["fit"]==fit,"result drift")
    audit=dict(receipt,program_sha256=program_hash,worker_exited=True,external_requests=0)
    files={OUTPUT[0]:receipt["output_sha256"],OUTPUT[1]:store(tmp/OUTPUT[1],audit)}
    seal=dict(FLAGS,stage="T1",parent=fit,program_sha256=program_hash,input_sha256=receipt["input_sha256"],
              files=files,rows=162,snapshots=27,worker_exited=True,prediction_sealed=True,scored=False)
    store(tmp/OUTPUT[2],dict(seal,digest=digest(seal)))
    verify(tmp,OUTPUT[2])
    for name in OUTPUT:(tmp/name).rename(w/name)
    verify(w,OUTPUT[2])


def main():
    ap=argparse.ArgumentParser()
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare",action="store_true")
    mode.add_argument("--verify-program",action="store_true")
    mode.add_argument("--input")
    ap.add_argument("--input-sha256")
    ap.add_argument("--program-sha256")
    args=ap.parse_args()
    basis=build_basis(W)
    record=program(basis)
    if args.prepare:
        check(not any((W/k).exists() for k in OUTPUT),"already predicted")
        store(W/PROGRAM,record)
    check(read(W/PROGRAM)==record,"program or inputs changed")
    pin=hashed(W/PROGRAM)
    if not args.input:
        print("T1 program",pin,"basis",record["basis"],"snapshots",len(basis["snapshots"]))
        return
    check(args.program_sha256==pin and args.input_sha256,"supply both SHA-256 pins")
    check(not any((W/k).exists() for k in (*OUTPUT,"t1_error.json")),"reserved")
    src=validate_path(args.input)
    try:
        with tempfile.TemporaryDirectory(dir=W) as folder:
            tmp=Path(folder)
            receipt=dispatch(basis,src,args.input_sha256,tmp)
            check(program(build_basis(W))==record and hashed(W/PROGRAM)==pin,"drift before seal")
            finish(tmp,W,receipt,FIT,pin)
    except Exception as exc:
        if not (W/OUTPUT[2]).exists() and not (W/"t1_error.json").exists():
            code=str(exc) if isinstance(exc,ValueError) and re.fullmatch("[a-z_]+",str(exc)) else "processing_failed"
            store(W/"t1_error.json",dict(FLAGS,status="error",code=code,parent=FIT,program=pin,rows=None))
        raise
    print("prediction seal",hashed(W/OUTPUT[2]),"rows",receipt["rows"])


if __name__=="__main__":
    main()
