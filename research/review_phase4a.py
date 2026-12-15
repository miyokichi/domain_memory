"""Controller-only 4A release of the experiment review record."""
from phase4_guard import preserve,regression
from phase4_io import FLAGS,ROOT,KIT,read,hashed,check,store,verify,location,digest
import sys,subprocess,re

EXTRA=("phase4_guard.py","phase4_io.py","demo_recovery.py","evidence_paths.py","resume_case.py",
       "tests/test_recovery.py","v04ab_start/inputs/common/confirmations.json",
       "v04ab_start/inputs/4a/cases.json","v04ab_start/inputs/4a/legacy.json","v04ab_start/inputs/4a/events.json")


def validate(path):
    gate=read(path/"gate.json")
    check(gate["pass"] and gate["run"]==path.name and gate["phase"]=="4A","4A review failed")
    check(all(hashed(path/k)==h for k,h in gate["artifacts"].items()),"4A artifacts changed")
    check(all(hashed(ROOT/k)==h for k,h in gate["code"].items()),"4A code changed")
    verify(path)
    check(preserve(path)==read(path/"preservation.json") and read(path/"scores.json")["passed"],"original drift")
    check(len(gate["tests"])==12 and all(gate["tests"].values()) and gate["digest"]==
          digest({k:v for k,v in gate.items() if k!="digest"}),"bad gate record")
    return hashed(path/"gate.json")


def review(path):
    check(not (path/"gate.json").exists(),"already reviewed")
    subprocess.run([sys.executable,"-B","report_recovery.py","--run",path.name,"--verify"],check=True,cwd=ROOT)
    log=subprocess.check_output([sys.executable,"-B","-m","unittest","discover","-s","tests","-p",
                                 "test_recovery.py","-v"],cwd=ROOT,stderr=subprocess.STDOUT).decode("utf8")
    tests={f"A{i:02}":bool(re.search(fr"test_A{i:02}_.*? \.\.\. ok",log)) for i in range(1,13)}
    check(all(tests.values()),"acceptance tests")
    completed=regression(path,EXTRA)
    check(completed["tests"]==344,"unexpected total")
    record=dict(FLAGS,regression=completed,acceptance=log,restored=True,independent_scoring=True,
                preserved=preserve(path),isolation=True)
    store(path/"verification.json",record)
    code={k:hashed(ROOT/k) for k in (*read(path/"manifest.json")["code"],"report_recovery.py","review_phase4a.py")}
    gate=dict(FLAGS,phase="4A",run=path.name,tests=tests,code=code,
              artifacts={p.name:hashed(p) for p in path.iterdir() if p.is_file()},
              reason="12 acceptance checks, offline replay, independent scoring, withdrawal and preservation passed")
    gate["pass"]=True
    store(path/"gate.json",dict(gate,digest=digest(gate)))
    print("4A pass",validate(path))


if __name__=="__main__":
    review(location("v04a",sys.argv[1]))
