"""DM-4D-1.0. T1 outer controller. No scoring, discovery or prediction retries."""
import argparse
import base64
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from phase4_io import ROOT, FLAGS, canonical, check, digest, fields, hashed, parse, reduced_env
from case_control_4d import atomic, evaluate, job_for, launch

RUN = ROOT/"results"/"v04d"/"run01"
FIT = "873264901b01efe15b21a97c4cad628597043951973e0150d7afdc8ea2bfa023"
S0 = "6d0d137402e941cd57242f08ad1f50a4a1b3211afde8559e7a13de06e8eeb4f6"
PREDICTOR = "372905a42b48a7785e50e70faabc94fa11504085ca69936abdb3b28f19dee7d7"
SEAL = "t1_program_seal.json"
WRITER = ["case_excel_4d.py","t1_excel_4d.py"]
TEST = "tests/test_transfer_4d.py"
PROGRAM = ["transfer_4d.py","t1_excel_4d.py",TEST,"README_t1_4d.md"]
NORMALIZATION = "案件 A14=knowledge_as_of B14=empty. Stage supplied only in the external request."
STAGES = [f"V{i}" for i in range(6)]
INPUT = ROOT/"v04d_start"/"transfer"/"t1.txt"


def fingerprint(raw):
    return sha256(raw).hexdigest()


def pinned(path,pin):
    check(hashed(path)==pin,"digest mismatch")
    data = path.read_bytes()
    check(fingerprint(data)==pin,"input drift")
    return data


def artifact(fit,name):
    return parse(pinned(RUN/name,fit["files"][name]))


def parents():
    fit = parse(pinned(RUN/"fit_seal.json",FIT))
    s0 = parse(pinned(RUN/"s0_program_seal.json",S0))
    check(fit["files"]["prediction_code.json"]==PREDICTOR and
          fit["policies"]==list("HKUCD") and sorted(fit["snapshots"])==STAGES,"fit identity")
    for base,files in [(RUN,fit["files"]),(ROOT,fit["code"]),(ROOT,s0["dependencies"])]:
        for name,h in files.items():
            check(hashed(base/name)==h,"protected artifact")
    return fit


def records(data,count):
    text = data.decode("ascii")
    lines = text.removesuffix("\n").split("\n")
    check(len(lines)==count and "\r" not in text,"record count or line endings")
    seen = set()
    out = []
    for line in lines:
        parts = line.split(" ")
        check(len(parts) in (4,5),"fields")
        cid,scope,*tokens = parts
        check(re.fullmatch(r"[A-Za-z0-9_-]{1,64}",cid) and cid.lower() not in seen,"case identity")
        seen.add(cid.lower())
        check(re.fullmatch("[PUSJ][AB][NR][12]",scope),"scope")
        values = []
        for token in tokens:
            m = re.fullmatch(r"([tb?])([am])([0-9]+(?:\.[0-9]+)?)([!~]?)",token)
            check(m and not (m[1]=="?" and m[4]),"measurement")
            values.append(list(m.groups()))
        out.append(dict(case_id=cid,scope=scope,tokens=values))
    return out


def audit(proof,code,job,output):
    expected = dict(code)
    expected["input.json"] = fingerprint(canonical(job)+b"\n")
    check(proof==dict(FLAGS,reads=sorted(expected),hashes=expected,exited=True,
                      external_requests=0,result=digest(output)),"isolation or result mismatch")


def generate(record,fit):
    spec = dict(record,fixed=artifact(fit,"protocol.json")["fixed"])
    value,proof = launch("t1_excel_4d",WRITER,spec)
    audit(proof,{n:hashed(ROOT/n) for n in ["phase4_io.py",*WRITER]},spec,value)
    fields(value,"original view desc ledger")
    check(value["desc"]["file"]=="DOC-"+record["case_id"]+".xlsx","generation identity")
    return value,proof


def project(fit,desc,data,pin,stage,policy):
    # This is a historical evaluation against an explicitly pinned head.
    state = artifact(fit,stage+".json")
    def head():
        return digest(artifact(fit,stage+".json"))
    check(head()==fit["snapshots"][stage] and state["stage"]==stage,"snapshot identity")
    job = job_for(state,fit["snapshots"][stage],policy,desc["meta"],data,pin)
    fields(job,"action state head policy request workbook")
    fields(job["request"],"case_id source_id lot_id knowledge_as_of source_sha256")
    out = evaluate(job,head)
    row = out["prediction"]
    audit(out["audit"],fit["worker"],job,row)
    refs = row["source_refs"]
    proof = refs.get("request",refs) if row["execution_status"]=="error" else refs
    check(row["knowledge_stage"]==stage and row["execution_status"] in {"ok","error"}
          and all(proof.get(k)==v for k,v in job["request"].items())
          and all(row[k] is v for k,v in FLAGS.items()),"row provenance")
    return out


def save_attempt(folder,ordinal,out):
    return atomic(folder,f"{ordinal:04}.json",out)


def structure(fit,rows,cases):
    """Descriptive overlap only, computed after child exit. No scores or selection."""
    known = artifact(fit,"development.json")["cases"]
    old = [v["D"]["prediction"]["source_refs"] for v in known.values()]
    seen = {r["case_id"]:r["source_refs"] for r in rows if r["execution_status"]=="ok"}
    stages = artifact(fit,"history.json")["stages"]

    def rule(scope,stage):
        return sorted({r["selector"] for r in stages[stage]["active"].values()
                       if scope==r["scope"] or r["scope"]==scope[:3]+"*"})

    def shape(doc):
        return tuple(sorted((m["status"],m.get("position") or "",m.get("statistic") or "")
                            for m in doc["measurements"]))

    def values(doc):
        return sorted((m.get("position") or "",m.get("statistic") or "",
                       Decimal(m["value"])*(1000 if m["unit"]=="µm" else 1))
                      for m in doc["measurements"])

    def key(doc):
        return "".join(doc[k] for k in ["purpose","family","mode","head"])

    counts = Counter(shape(doc) for doc in seen.values())
    result = []
    for c in cases:
        meta = c["meta"]
        scope = key(meta)
        doc = seen.get(meta["case_id"])
        row = dict(case_id=meta["case_id"],scope=scope,confirmed={v:bool(rule(scope,v)) for v in STAGES},
                   new_document=all(meta["source_id"]!=x["source_id"] for x in old),
                   new_lot=all(meta["lot_id"]!=x["lot_id"] for x in old),observable=bool(doc))
        if doc:
            similar = [x for x in old if shape(x)==shape(doc)]
            scoped = [x for x in similar if key(x)==scope]
            row.update(same_structure=len(similar),same_scope_structure_other_lot=any(
                x["lot_id"]!=meta["lot_id"] for x in scoped),
                same_rule_new_values=bool(scoped and rule(scope,"V0") and
                    all(values(x)!=values(doc) for x in scoped)),
                other_cases_same_structure=counts[shape(doc)]-1)
        result.append(row)
    return dict(FLAGS,reference=sorted(known),rows=result,distinct_observed_structures=len(counts),
                unconfirmed={v:sum(not x["confirmed"][v] for x in result) for v in STAGES},
                basis="observed status, position, statistic multiset. Scope and nm values compared separately")


def execute(base,src,expected,count,program):
    formal = base==RUN
    if formal:
        check(src==INPUT and count==22 and program==verify_program(),"formal boundary")
    else:
        check(program=="mock" and base.parent==ROOT and src==base/"lab.txt","lab boundary")
    check(base.resolve()==base.absolute() and not (base/"prediction_seal.json").exists(),"run closed")
    folder = base/"transfer"
    folder.mkdir(exist_ok=False)  # Reserve once, including failed attempts.
    step = "input"
    jobs = []
    files = {}
    def write(path,value):
        h = atomic(path.parent,path.name,value)
        files[path.relative_to(base).as_posix()] = h
        return h
    def recheck():
        for name,h in files.items():
            check(hashed(base/name)==h,"artifact drift")
        check(hashed(src)==expected,"source drift")
    try:
        fit = parents()
        records_in = records(pinned(src,expected),count)
        bundle = folder/"bundle"
        originals = folder/"originals"
        attempts = folder/"attempts"
        for path in [bundle,originals,attempts]:
            path.mkdir()
        step = "generation"
        pins, writers, mapping, cases = {},[],{},[]
        for item in records_in:
            generated,proof = generate(item,fit)
            desc = generated["desc"]
            name = desc["file"]
            a = write(originals/name,base64.b64decode(generated["original"],validate=True))
            b = write(bundle/name,base64.b64decode(generated["view"],validate=True))
            pins[name] = b
            writers.append(dict(name=name,original=a,view=b,audit=proof))
            mapping[item["case_id"]] = generated["ledger"]
            cases.append(desc)
        pins["cases.json"] = write(bundle/"cases.json",cases)
        pins["mapping.json"] = write(bundle/"mapping.json",mapping)
        source_pin = write(folder/"source_seal.json",dict(FLAGS,parent=program,input_sha256=expected,
                           normalization=NORMALIZATION,writers=writers,files=pins))
        recheck()
        step = "projection"
        rows = []
        for desc in cases:
            name = desc["file"]
            for stage in STAGES:
                for policy in fit["policies"]:
                    data = pinned(bundle/name,pins[name])
                    out = project(fit,desc,data,pins[name],stage,policy)
                    i = len(jobs)
                    h = save_attempt(attempts,i,out)
                    files[f"transfer/attempts/{i:04}.json"] = h
                    row = out["prediction"]
                    rows.append(row)
                    jobs.append(dict(ordinal=i,case_id=row["case_id"],stage=stage,policy=policy,
                                     status=row["execution_status"],record_sha256=h,audit=out["audit"]))
        step = "sealing"
        keys = {(r["knowledge_stage"],r["policy"],r["case_id"]) for r in rows}
        check(len(keys)==len(rows)==30*count,"incomplete matrix")
        pins["predictions.json"] = write(bundle/"predictions.json",dict(rows=rows))
        manifest = write(bundle/"manifest.json",dict(FLAGS,fit_sha256=FIT,program_sha256=S0,
                                                   prediction_exited=True,files=pins))
        write(folder/"structure.json",structure(fit,rows,cases))
        write(folder/"audit.json",dict(FLAGS,jobs=jobs,parent=source_pin,external_requests=0,retries=0))
        recheck()
        check(fit==parents() and (not formal or program==verify_program()),"protected change")
        seal = dict(FLAGS,parent=source_pin,program=program,fit_sha256=FIT,s0_sha256=S0,
                    manifest_sha256=manifest,files=files,rows=len(rows),cases=count,
                    failed=sum(r["execution_status"]=="error" for r in rows),prediction_exited=True)
        atomic(base,"prediction_seal.json",seal)
        return seal
    except Exception as exc:
        atomic(folder,"failure.json",dict(FLAGS,step=step,completed=len(jobs),files=files,
                                         error=type(exc).__name__,retries=0,program=program))
        raise



def dependencies():
    return {name:hashed(ROOT/name) for name in PROGRAM}


def self_test():
    result = subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",TEST],
                            cwd=ROOT,env=reduced_env(ROOT),stdin=subprocess.DEVNULL,
                            capture_output=True,timeout=300)
    h = re.fullmatch(rb"mock_prediction_seal ([0-9a-f]{64})\r?\n",result.stdout)
    count = re.search(rb"Ran (\d+) tests in ",result.stderr)
    check(result.returncode==0 and h and count and result.stderr.strip().endswith(b"OK"),"mock failure")
    return dict(passed=int(count[1]),mock_prediction_seal_sha256=h[1].decode("ascii"),
                cases=3,rows=90,failed_rows=0,formal=False,scored=False)


def program_record(tests):
    fit = parents()
    return dict(FLAGS,parent=S0,fit_sha256=FIT,prediction_code=PREDICTOR,
                dependencies=dependencies(),worker=fit["worker"],protocol="DM-4D-1.0",
                generator=["phase4_io.py",*WRITER],tests=tests,normalization=NORMALIZATION,
                worker_input="action, state, head, policy, request and workbook only",
                input=INPUT.relative_to(ROOT).as_posix(),cases=22,policies=fit["policies"],
                stages=STAGES,rows=660,retries=0,external_requests=0,
                transfer_received=False,scoring_executed=False)


def verify_program(pin=None):
    path = RUN/SEAL
    pin = pin or hashed(path)
    obj = parse(pinned(path,pin))
    check(obj==program_record(obj["tests"]),"controller changed")
    return pin


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--test",action="store_true")
    mode.add_argument("--prepare",action="store_true")
    mode.add_argument("--verify-program",action="store_true")
    mode.add_argument("--input",type=Path)
    parser.add_argument("--input-sha256")
    parser.add_argument("--program-sha256")
    args = parser.parse_args()
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.flags.utf8_mode,
          "require -I -S -B -X utf8")
    if args.input is not None:
        check(args.input.absolute()==INPUT and args.program_sha256 is None and
              re.fullmatch("[0-9a-f]{64}",args.input_sha256 or ""),"transfer arguments")
        result = execute(RUN,INPUT,args.input_sha256,22,verify_program())
        print("sealed",result["rows"],result["failed"],hashed(RUN/"prediction_seal.json"),
              result["manifest_sha256"])
        return
    check(args.input_sha256 is None,"no transfer arguments")
    if args.verify_program:
        check(re.fullmatch("[0-9a-f]{64}",args.program_sha256 or ""),"missing program pin")
        print("verified",verify_program(args.program_sha256))
        return
    check(args.program_sha256 is None,"unexpected pin")
    before = program_record(None)
    tests = self_test()
    check(before==program_record(None),"changed during self-test")
    if args.prepare:
        before["tests"] = tests
        print("prepared",verify_program(atomic(RUN,SEAL,before)))
    print(canonical(tests).decode("ascii"))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        # Never forward exceptions containing input bytes, case IDs or child stderr.
        print("stopped",type(exc).__name__,file=sys.stderr)
        sys.exit(1)
