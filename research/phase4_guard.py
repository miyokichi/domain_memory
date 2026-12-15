"""Inventory and offline regression in an independent disposable source tree."""
from pathlib import Path
from hashlib import sha256
import json,os,sys,subprocess,re,tempfile,venv
ROOT=Path(__file__).resolve().parent
KIT=ROOT/"v04ab_start"
FLAGS=dict(synthetic=True,shadow=True,can_decide=False,can_publish=False)

def check(ok,msg):
    if not ok: raise ValueError(msg)

def safe(p):
    check(not p.is_symlink() and not getattr(p,"is_junction",lambda:False)() and
          (not p.is_file() or p.stat().st_nlink==1),"link "+str(p))
    return p

def hashed(p):
    return sha256(safe(p).read_bytes()).hexdigest()

def walk(d):
    for p in safe(d).iterdir():
        if p.name=="__pycache__": continue
        safe(p)
        if p.is_dir(): yield from walk(p)
        elif p.is_file(): yield p

def kit():
    sums=KIT/"SHA256SUMS.txt"
    check(hashed(sums)=="0334890d755dfafd2ffa16a1385a714f7cf74fa2d2e48972bed65426b99939fa","kit seal")
    found={}
    for line in sums.read_text(encoding="utf8").splitlines():
        h,k=line.split("  ")
        check(re.fullmatch("[0-9a-f]{64}",h) and k not in found and (KIT/k).resolve().is_relative_to(KIT)
              and Path(k).as_posix()==k and ".." not in Path(k).parts,"kit path")
        found[k]=h
    actual={p.relative_to(KIT).as_posix():hashed(p) for p in walk(KIT) if p!=sums}
    check(len(found)==16 and found==actual,"kit manifest")
    return found

def inventory():
    kit()
    paths=[]
    for p in ROOT.iterdir():
        if p.name in ("examples","tests","v04ab_start") or p.name.startswith("v03"):
            paths.extend(walk(p))
        elif p.name=="results":
            for d in safe(p).iterdir():
                if d.name.startswith(("v02","v03")): paths.extend(walk(d))
        elif p.is_file() and (p.suffix in (".py",".md",".zip",".html") or p.name in (".gitignore","expansion_inputs.json")):
            paths.append(p)
    return {p.relative_to(ROOT).as_posix():[p.stat().st_size,hashed(p)] for p in sorted(paths)
            if p.suffix in (".py",".json",".md",".zip",".xlsx",".html",".txt") or p.name==".gitignore"}

def exclusive(p,data):
    with p.open("x",encoding="utf8") as f:json.dump(data,f,sort_keys=True,ensure_ascii=False,separators=(",",":"))

def begin(path):
    before=inventory()
    git=lambda *args:subprocess.check_output(["git",*args],cwd=ROOT)
    state=dict(FLAGS,files=before,status=git("status","--short").decode().splitlines(),
               diff_sha256=sha256(git("diff","--no-ext-diff")).hexdigest(),
               staged_sha256=sha256(git("diff","--cached","--no-ext-diff")).hexdigest(),
               python=sys.version.split()[0])
    path.mkdir(parents=True,exist_ok=False)
    exclusive(path/"original.json",state)
    print("Protected",len(before),"files",hashed(path/"original.json"),flush=True)

def preserve(path):
    orig=json.loads((path/"original.json").read_bytes())
    changed=[]
    original=ROOT/"results/v04a/run01/original.json"
    check(hashed(original)=="78271af766e8c3e0d5968c0bdf3f0d5cdcdda338fe458ffc36592aea6f340934"
          and hashed(path/"original.json")==hashed(original),"original seal")
    for k,v in orig["files"].items():
        p=ROOT/k
        if not p.is_file() or [p.stat().st_size,hashed(p)]!=v:changed.append(k)
    for args,key in [([], "diff_sha256"),(["--cached"],"staged_sha256")]:
        check(sha256(subprocess.check_output(["git","diff",*args,"--no-ext-diff"])).hexdigest()==orig[key],"tracked diff")
    check(not changed and len(kit())==16,str(changed))
    return dict(FLAGS,protected=len(orig["files"]),changed=changed,original=hashed(path/"original.json"))

def regression(path,extra=(),full=True):
    before=preserve(path)
    ledger=json.loads((path/"original.json").read_bytes())["files"]
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        root=Path(tmp)/"dm"
        def copy(p,to):
            safe(p)
            to.parent.mkdir(parents=True,exist_ok=True)
            with to.open("xb") as out:out.write(p.read_bytes())
            check(hashed(p)==hashed(to) and not p.samefile(to),"copy")
        for k in dict.fromkeys([*ledger,*extra]):
            if (k.startswith("v04ab_start/") and k not in extra) or Path(k).suffix not in (".json",".xlsx",".py",".md"): continue
            copy(ROOT/k,root/k)
        # Only the scripted Excel regression needs this sibling package.
        parent = ROOT.parent.parent if ROOT.name == "research" else ROOT.parent
        pkg = parent / "little_agent" / "little_agent"
        sibling=Path(tmp)/"little_agent"
        for p in pkg.rglob("*.py"):
            if "__pycache__" in p.parts:continue
            check(p.resolve().is_relative_to(pkg),"external library link")
            copy(p,sibling/"little_agent"/p.relative_to(pkg))
        venv.EnvBuilder(with_pip=False,symlinks=False).create(sibling/".venv")
        yaml=pkg.parent/".venv/Lib/site-packages/yaml"
        for p in safe(yaml).glob("*.py"):
            check(not p.is_symlink() and p.resolve().parent==yaml.resolve(),"yaml link")
            target=sibling/".venv/Lib/site-packages/yaml"/p.name
            target.parent.mkdir(exist_ok=True)
            with target.open("xb") as stream:stream.write(p.read_bytes())
            check(not p.samefile(safe(target)),"shared package")
        env={k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR","PATH")}
        env.update(HOME=tmp,USERPROFILE=tmp,TEMP=tmp,TMP=tmp,TMPDIR=tmp,PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1")
        log=[]
        def run(*args):
            r=subprocess.run([sys.executable,"-B","-X","utf8",*args],env=env,cwd=root,capture_output=True,timeout=150)
            output=(r.stderr+r.stdout).decode("utf8","replace").replace(tmp,"<temporary>")
            print(args,output[:360] if r.returncode==0 else output[-2300:],flush=True)
            check(r.returncode==0 and "skipped=" not in output,"regression failure")
            log.append(dict(args=list(args),exit=0,output=output[:560]))
            return output
        out=run("-m","unittest","discover","-s","tests")
        count=int(re.search("Ran ([0-9]+) tests",out)[1])
        check(count>=332 and (extra or count==332),"test count")
        run("demo.py")
        if full:
            for script in ["expansion_run","audit_followup","demo_scope","demo_verification","report_verification",
                           "reform_memory","reform_transfer","report_reformation"]:
                run(script+".py","--verify") if script!="audit_followup" else run(script+".py")
            run("-m","unittest","discover","-s","tests","-k","t16","-v")
            run("-m","unittest","discover","-s","tests","-k","phase3_remains","-v")
            s14=json.loads((root/"results/v03f2/run01/histories.json").read_bytes())["S14"]["history"][-1]["status"]
            check(s14=="evidence_conflict","S14")
        check(preserve(path)==before,"preservation")
        return dict(before,tests=count,log=log,skipped=0,full=full)
