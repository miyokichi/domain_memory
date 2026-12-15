"""3F.2: separate synthetic predictions, archived observations and external grading."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from semantic_proposal import nonempty, require
from semantic_transfer import canonical

ROOT = Path(__file__).resolve().parent
PACK = ROOT/"v03f2_start"
INPUT = PACK/"inputs"
OUT = ROOT/"results/v03f2/run01"
MODULES = ("scope_worker.py","concept_scope.py","semantic_transfer.py","semantic_proposal.py","context_diff.py")
FILES = ("model.json","facts.json","scenarios.json")
ARTIFACTS = ("pools.json","histories.json","predictions.json")


def read(p):
    return json.loads(p.read_bytes())


def checksum(p):
    return sha256(p.read_bytes()).hexdigest()


def save(p,data):
    with p.open("xb") as f:
        f.write((canonical(data)+"\n").encode())


def copy_new(source,target):
    with target.open("xb") as f:
        f.write(source.read_bytes())


def dependencies():
    return dict(inputs={k:checksum(INPUT/k) for k in FILES},code={k:checksum(ROOT/k) for k in MODULES})


def isolated(folder, restore):
    deps = dependencies()
    scenarios = read(INPUT/"scenarios.json")
    scopes = {s["id"]:s["scope"] for s in scenarios}
    require(len(scopes)==len(scenarios) and all(map(nonempty,scopes)),"bad branch IDs")
    with TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        env = {k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR")}
        env.update(HOME=tmp,USERPROFILE=tmp,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
        def invoke(action, h="none"):
            proc = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8","scope_worker.py",action,h],
                                  cwd=work,env=env,capture_output=True,encoding="utf8",timeout=40)
            require(proc.returncode==0,proc.stderr)
        for name in MODULES:
            copy_new(ROOT/name,work/name)
        copy_new(INPUT/"model.json",work/"model.json")
        save(work/"scopes.json",scopes)
        if restore:
            for name in ARTIFACTS:
                copy_new(folder/name,work/name)
        else:
            invoke("freeze")
            copy_new(work/"pools.json",folder/"pools.json")
        h=checksum(folder/"pools.json")
        for name in ("scenarios.json","facts.json"):
            copy_new(INPUT/name,work/name)
        invoke("restore" if restore else "run",h)
        require(deps==dependencies() and all(checksum(work/k)==v for part in deps.values()
                                             for k,v in part.items()),"inputs changed")
        if not restore:
            for name in ("histories.json","predictions.json"):
                copy_new(work/name,folder/name)
    return dict(deps,files={name:checksum(folder/name) for name in ARTIFACTS},branches=len(scopes))


def simulate(folder):
    folder=folder.resolve()
    require(folder.is_relative_to(ROOT),"outside project")
    folder.mkdir(parents=True,exist_ok=False)
    save(folder/"manifest.json",isolated(folder,False))


def restart(folder):
    manifest = read(folder/"manifest.json")
    require(manifest["files"]=={name:checksum(folder/name) for name in ARTIFACTS},"changed files")
    require(isolated(folder,True)==manifest,"failed to restore")
    return manifest["branches"]


def score(folder):
    restart(folder)
    path = folder/"predictions.json"
    scorer = PACK/"score.py"
    require(checksum(scorer)=="c372c2127c92f2d6938de0d263848a12bf62bcc3347a0dac55fa09f79cb3449d",
            "scorer changed")
    proc = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",str(scorer),str(path)],
                          capture_output=True,encoding="utf8")
    require(proc.stdout,proc.stderr)
    grade = json.loads(proc.stdout)
    require(proc.returncode==int(bool(grade["failures"])),"scorer failure")
    return dict(grade,manifest_sha256=checksum(folder/"manifest.json"),scorer_sha256=checksum(scorer))


def main(verify):
    from scope_observations import investigate
    if verify:
        require(read(OUT/"observations.json")==investigate(),"archived review changed")
        require(score(OUT)==read(OUT/"scores.json"),"score mismatch")
        with TemporaryDirectory(dir=ROOT) as tmp:
            folder=Path(tmp)/"check"
            simulate(folder)
            require(read(folder/"manifest.json")==read(OUT/"manifest.json"),"prediction changed")
        print("Verified archived observations, restart, byte-identical replay and independent scores.")
    else:
        observations = investigate()
        simulate(OUT)
        save(OUT/"observations.json",observations)
        result = score(OUT)
        save(OUT/"scores.json",result)
        print(result)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true")
    main(parser.parse_args().verify)
