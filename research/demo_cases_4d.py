"""DM-4D-1.0 outer controller. I0/I1 only. No scoring or formal event discovery."""
import argparse
import base64
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

from phase4_io import (ROOT, FLAGS, canonical, check, digest, hashed, read, location,
                       reduced_env, verify)
from case_control_4d import (WORKER, atomic, batch, launch, run, snapshot_job, verify_record)
from case_decision_4d import empty, decide
from case_dev_4d import example, dev_stages, replay_dev
from case_history_4d import apply
from case_scope_4d import initial, FIXED, QUESTIONS, POLICIES, DOMAIN
from case_sources_4d import META, CONVENTION, NOTES, MEASURE, observe
from case_worker_4d import REQUEST

LEDGER = "106449d8cf720b3ceb8e1616f82b721681e3c86cfb4f22aeb7e6540ea5186751"
D0 = "c1f5a024cd55366389ea905c73183ca6652993d44a56bf4525fbd8d6df17c5b3"
COMBINED = "e54dea7a0d94a6abfab4251cb2e511e599f325f18b7a0ca802a018d707a25b69"
LEGACY = ["original.json","baseline.json","legacy_replay.json","combined_tests.json","release_tests.json"]
TESTS = ["tests/test_cases_4d_"+k+".py" for k in ("sources","decision","history","worker","protocol")]
CODE = ["phase4_io.py",*WORKER,"case_control_4d.py","demo_cases_4d.py",
        "case_excel_4d.py","case_dev_4d.py","case_dev_replay_4d.py",*TESTS]
PROTOCOL = "DM-4D-1.0"


def protocol():
    return dict(FLAGS,protocol=PROTOCOL,mode="offline",policies=POLICIES,fixed=FIXED,
                domain=DOMAIN,order=QUESTIONS,budgets=[0,1,2,3],cost_per_confirmation=1,
                stages=["V0","V1","V2","V3","V4","V5"],
                features=dict(coarse=["purpose","family","mode",*FIXED],
                              fine=["purpose","family","mode","head",*FIXED]),
                purpose_is_partition=True,head_wildcard=["1","2"],position_hypotheses=["B","T"],
                initial=initial(),convention=CONVENTION,
                actions=dict(confirm="synthetic event_id scope selector",
                             revoke="synthetic event_id kind target_event_id",
                             limit="synthetic event_id kind scope new_rule_id limit_nm replaces"),
                excel={"案件":META.split(),"測定結果":list(MEASURE.values()),"注記台帳":list(NOTES.values())},
                request=REQUEST.split(),output=sorted(empty("",initial(),"D")),
                decimal="exact decimal strings, nm or µm; inclusive minimum",
                max_external_requests=0,worker=["phase4_io.py",*WORKER],
                limits=dict(timeout_seconds=90,max_workbook_bytes=8000000,one_policy_one_case=True),
                transport="one xlsx as base64, pinned raw SHA-256",
                serialization="UTF-8 sorted keys compact JSON with one final LF, IDs exclude LF",
                evaluation_excludes="all dev fixtures, demos, traces and branches")


def initial_material():
    state = initial()
    job = snapshot_job(state,digest(state))
    a,one = run(job)
    b,two = run(job)
    check(a==b and a["state"]==state and a["next"]["question"]=="Q1","V0 replay")
    return a,[one,two]


def development():
    """Known examples and a separate dev-only alternative history."""
    state = initial()
    head = digest(state)
    artifacts, cases, writers = {},{},{}
    for name,purpose in [("P01","P"),("P01","U"),("P02","S"),("P03","J"),("P01","missing")]:
        key = "dev-"+name+"-"+purpose
        spec = example(name,"P" if purpose=="missing" else purpose)
        spec["meta"].update(case_id=key,source_id="source-"+key)
        if purpose=="missing":
            spec["notes"] = []
        payload,proof = launch("case_excel_4d",["case_excel_4d.py"],spec)
        data = base64.b64decode(payload,validate=True)
        pin = sha256(data).hexdigest()
        artifacts[key+".xlsx"] = data
        writers[key] = dict(proof,source_sha256=pin)
        results = batch(state,head,spec["meta"],data,pin,lambda: head)
        check(all(r["prediction"]["execution_status"]=="ok" for r in results.values()),"dev execution")
        if purpose=="missing":
            missing = results
        else:
            cases[key] = results
    # Separate development-only branches leave the formal V0 untouched.
    absent = dict(initial(),rules=[],confirmed_state_count=0)
    lost = apply(state,dict(synthetic=True,event_id="dev-remove",kind="revoke",target_event_id="K01"))
    bottom = observe(artifacts["dev-P01-P.xlsx"])
    top = observe(artifacts["dev-P01-U.xlsx"])
    walk = [missing["D"]["prediction"],decide(bottom,absent,"D"),
            cases["dev-P01-P"]["D"]["prediction"],cases["dev-P01-U"]["D"]["prediction"],
            decide(bottom,lost,"D"),decide(top,lost,"D"),
            cases["dev-P02-S"]["D"]["prediction"],cases["dev-P03-J"]["D"]["prediction"]]
    stages = dev_stages()
    check(all(replay_dev(s)==s for s in stages),"development history replay")
    artifacts["development.json"] = dict(FLAGS,include_in_transfer=False,cases=cases,
        missing=missing,writers=writers,walkthrough=walk,dev_history=stages,
        replayed=6,development_branches=dict(absent=absent,withdrawn=lost),
        note="separate fixtures only, not observations or events for formal evaluation")
    return artifacts


def protect(root):
    check(hashed(root/"original.json")==LEDGER and hashed(root/"legacy_replay.json")==D0,"D0 pin")
    legacy = verify(root,"legacy_replay.json")
    verify_record(root,"combined_tests.json",COMBINED,D0)
    release = verify(root,"release_tests.json")
    check(release["parent"]==COMBINED and release["code"]=={k:hashed(ROOT/k) for k in CODE}
          and release["tests"]==451 and release["exit"]==0 and release["isolated"] is True,
          "isolated regression or code changed")
    old = read(root/"original.json")
    baseline = read(root/"baseline.json")
    check(baseline["tests"]==412 and baseline["parent"]==LEDGER and
          all(v["exit"]==0 for v in baseline["log"]) and legacy["result"]=="verified "+old["gates"]["v04c"],
          "baseline")
    for k,(size,h) in old["files"].items():
        path = ROOT/k
        check(path.stat().st_size==size and hashed(path)==h,"protected file drift "+k)
    for extra,expected in zip(([],["--cached"]),old["git"],strict=True):
        raw = subprocess.check_output(["git","--no-optional-locks","diff","--no-ext-diff","--no-textconv",*extra],
                                     cwd=ROOT)
        check(sha256(raw).hexdigest()==expected,"tracked work changed")
    return dict(FLAGS,ledger=LEDGER,files_checked=len(old["files"]),unchanged=True,
                gates=old["gates"],legacy_tests=412)


def code_hashes():
    return {k:hashed(ROOT/k) for k in [*CODE,"README_phase4d.md"]}


def dev_tests():
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        w = Path(temp)
        for name in CODE:
            path = w/name
            path.parent.mkdir(exist_ok=True)
            with path.open("xb") as f:
                f.write((ROOT/name).read_bytes())
            check(hashed(path)==hashed(ROOT/name),"test copy drift")
        args = ["-B","-X","utf8","-m","unittest","discover","-s","tests","-p","test_cases_4d*.py","-v"]
        result = subprocess.run([sys.executable,*args],cwd=w,env=reduced_env(w),
                                capture_output=True,timeout=200)
        lines = (result.stderr+result.stdout).decode("utf8","replace").splitlines()
        check(result.returncode==0 and "OK" in lines,"development tests failed: "+str(lines[-12:]))
        passed = sorted(line.split(" ... ")[0] for line in lines if line.endswith(" ... ok"))
        check(any(line.startswith(f"Ran {len(passed)} tests in ") for line in lines) and len(passed)==39,
              "test count or skip")
        return dict(FLAGS,isolated=True,tests=len(passed),passed=passed,command=args,
                    previous=412,formal_inputs=False)


def write_group(root,artifacts):
    return {k:atomic(root,k,v) for k,v in artifacts.items()}


def freeze(root):
    check({p.name for p in root.iterdir()}==set(LEGACY),"reserved run")
    before = protect(root)
    code = code_hashes()
    tests = dev_tests()
    dev = development()
    obj,audits = initial_material()
    check(protect(root)==before and code_hashes()==code,"drift during preparation")
    files = {k:hashed(root/k) for k in LEGACY}
    files.update(write_group(root,{"protocol.json":protocol(),"tests.json":tests,
                                  "preservation.json":before,**dev}))
    p = atomic(root,"protocol_seal.json",dict(FLAGS,parent=files["release_tests.json"],protocol=PROTOCOL,files=files,
                    code=code,python=sys.version.split()[0],stage="I1"))
    v0 = write_group(root,{"V0.json":obj["state"],"before_Q1.json":obj["next"],
                           "initial_audit.json":dict(FLAGS,workers=audits,identical=True)})
    check(code_hashes()==code and protect(root)==before,"drift at commit")
    verify_record(root,"protocol_seal.json",p,files["release_tests.json"])
    return atomic(root,"initial_seal.json",dict(FLAGS,parent=p,files=v0,stage="V0",
                  snapshot_id=digest(obj["state"]),commitment=digest(obj["next"]),budget_spent=0,
                  formal_events=0,transfer_released=False,scoring_released=False,completed=False))


def replay(root,pin):
    p = hashed(root/"protocol_seal.json")
    contract = verify_record(root,"protocol_seal.json",p,hashed(root/"release_tests.json"))
    seal = verify_record(root,"initial_seal.json",pin,p)
    check(contract["code"]==code_hashes() and contract["python"]==sys.version.split()[0],"code drift")
    check(read(root/"protocol.json")==protocol() and protect(root)==read(root/"preservation.json"),"inputs")
    state = read(root/"V0.json")
    plan = read(root/"before_Q1.json")
    check(digest(state)==seal["snapshot_id"] and digest(plan)==seal["commitment"],"initial pin")
    result,audits = initial_material()
    check(result["state"]==state and result["next"]==plan and
          audits==read(root/"initial_audit.json")["workers"],"initial replay")
    for name,item in development().items():
        raw = item if isinstance(item,bytes) else canonical(item)+b"\n"
        check(sha256(raw).hexdigest()==contract["files"][name],"dev mismatch "+name)
    check(code_hashes()==contract["code"] and protect(root)==read(root/"preservation.json"),"final drift")
    print("protocol",p,"initial",pin,"V0",digest(state),"Q1",digest(plan))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--freeze",action="store_true")
    group.add_argument("--verify",metavar="INITIAL_SHA256")
    group.add_argument("--test",action="store_true")
    args = parser.parse_args()
    folder = location("v04d","run01")
    if args.test:
        print("isolated development tests",dev_tests()["tests"])
    else:
        pin = freeze(folder) if args.freeze else args.verify
        replay(folder,pin)
