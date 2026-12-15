"""Append the experiment review only after independent replay and protected regression."""
import sys,subprocess,re
from phase4_io import FLAGS,ROOT,check,read,store,hashed,location,digest
from phase4_guard import regression,preserve
from review_phase4a import EXTRA,validate
from report_synthesis import sealed,SCORERS


def review(w):
    check(not (w/"gate.json").exists(),"review already present")
    parent=sealed(w)
    parent_hash=validate(parent)
    check(read(w/"scores.json")["passed"],"independent check")
    sources=(*read(w/"manifest.json")["code"],*SCORERS,"review_phase4a.py","review_phase4b.py",
             "tests/test_rule_space.py","tests/test_question_plan.py")
    before={k:hashed(ROOT/k) for k in sources}
    logs=[]
    def record(*args):
        result=subprocess.run([sys.executable,"-B","-X","utf8",*args],cwd=ROOT,capture_output=True)
        out=(result.stdout+result.stderr).decode("utf8")
        print(out[-620:],flush=True)
        check(result.returncode==0,"failed "+" ".join(args))
        logs.append(dict(args=list(args),output=out))
        return out
    record("report_recovery.py","--run",parent.name,"--verify")
    record("report_synthesis.py","--run",w.name,"--verify")
    unit="".join(record("-m","unittest","discover","-s","tests","-p",name,"-v")
                 for name in ("test_rule_space.py","test_question_plan.py"))
    tests={f"B{i:02}":bool(re.search(fr"test_B{i:02}_.*? \.\.\. ok",unit)) for i in range(1,15)}
    check(all(tests.values()),"acceptance")
    extra=(*EXTRA,*sources,"v04ab_start/inputs/4b/search.json","v04ab_start/inputs/4b/questions.json")
    completed=regression(parent,extra)
    check(completed["tests"]==358 and completed["skipped"]==0,"regression")
    check(parent_hash==validate(sealed(w)) and preserve(parent)==read(w/"preservation.json")
          and all(hashed(ROOT/k)==v for k,v in before.items()),"post-regression drift")
    store(w/"verification.json",dict(FLAGS,log=logs,regression=completed))
    g=dict(FLAGS,phase="4B",run=w.name,tests=tests,parent=parent_hash,code=before,
           files={p.name:hashed(p) for p in w.iterdir() if p.is_file()},
           reason="14 checks, independent enumeration and scoring, fresh replay, 358 tests, preservation")
    g["pass"]=True
    store(w/"gate.json",dict(g,digest=digest(g)))
    print("4B pass",hashed(w/"gate.json"))


if __name__=="__main__":
    review(location("v04b",sys.argv[1]))
