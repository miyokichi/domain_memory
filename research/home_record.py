"""Freeze home-only reports in new directories. No experimental inputs are discovered."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from phase4_io import ROOT, FLAGS, canonical, check, hashed, reduced_env
from case_control_4d import atomic

GATE=ROOT/"results/v04d/run01/gate_phase4d.json"
PIN="0595baed17eddfeac8b5c2d2e83096cf310635bdc8ec882104b8430387bfeec9"
OUT=ROOT/"results/dm_home"


def verify(folder):
    gate=json.loads((folder/"gate.json").read_bytes())
    for name,pin in gate["files"].items():
        check(Path(name).name==name and hashed(folder/name)==pin,"artifact mismatch")
    check(hashed(GATE)==PIN,"4D gate changed")
    return hashed(folder/"gate.json")


def freeze(stage,tests,modules,summary,usage,status,limits,extra=None):
    check(hashed(GATE)==PIN,"4D gate changed")
    files={f:hashed(ROOT/f) for f in ["home_record.py",*tests,*modules]}
    results=[]
    for name in tests:
        start=time.monotonic()
        cmd=[sys.executable,"-I","-S","-B","-X","utf8",name,"-v"]
        p=subprocess.run(cmd,cwd=ROOT,env=reduced_env(ROOT),capture_output=True,timeout=180)
        output=p.stderr.decode()
        if p.returncode or not output.strip().endswith("OK"):
            raise RuntimeError(output[-1300:])
        results.append(dict(command=["python",*cmd[1:]],log=output,seconds=round(time.monotonic()-start,3),
                            passed=output.count(" ... ok")))
    check(all(hashed(ROOT/f)==h for f,h in files.items()),"changed during tests")
    base=OUT/stage
    check(base.resolve()==base,"folder")
    base.mkdir(parents=True,exist_ok=True)
    run=next(base/f"run{i:02}" for i in range(1,1000) if not (base/f"run{i:02}").exists())
    run.mkdir()
    refs={}
    def write(name,data):
        refs[name]=atomic(run,name,data)
    write("manifest.json",dict(FLAGS,stage=stage,files=files,parent_4d=PIN))
    write("tests.json",dict(FLAGS,checks=results,passed=sum(r["passed"] for r in results)))
    write("audit.json",dict(FLAGS,kept_4d_partial=True,official_inputs_used=False,
                            inference_during_tests=0,details=extra or {}))
    write("comparison.md",f"# {stage} 合成試験\n\n{summary}\n\n## 使用方法\n\n{usage}\n\n## 確認範囲\n\n{limits}\n".encode())
    atomic(run,"gate.json",dict(FLAGS,stage=stage,files=refs,status=status,limits=limits,
                               operational_release=False))
    print(stage,run.name,verify(run),sum(x["passed"] for x in results))
