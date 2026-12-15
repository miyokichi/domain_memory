"""Shared file format. No application imports. Isolated jobs have a closed read list."""
import json,sys,os,re
from pathlib import Path
from hashlib import sha256
import tempfile, subprocess

FLAGS=dict(synthetic=True,shadow=True,can_publish=False,can_decide=False)
ROOT=Path(__file__).resolve().parent
KIT=ROOT/"v04ab_start"


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def canonical(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(",",":")).encode()


def digest(obj):
    return sha256(canonical(obj)).hexdigest()


def parse(raw):
    def unique(rows):
        obj=dict(rows)
        check(len(rows)==len(obj),"duplicate JSON key")
        return obj
    value=json.loads(raw,object_pairs_hook=unique)
    canonical(value)
    return value


def text(s):
    return isinstance(s,str) and bool(s.strip())


def fields(d,keys):
    check(isinstance(d,dict) and set(d)==set(keys.split()),"unexpected fields")


def read(p):
    return parse(p.read_bytes())


def hashed(p):
    check(p.resolve()==p.absolute() and p.stat().st_nlink==1,"unsafe file")
    return sha256(p.read_bytes()).hexdigest()


def store(p,obj):
    raw=canonical(obj)+b"\n"
    with p.open("xb") as f:f.write(raw)
    return hashed(p)


def start(folder,name,data):
    check(folder.resolve()==folder and folder.is_relative_to(ROOT),"bad run path")
    folder.mkdir(parents=True,exist_ok=True)
    store(folder/name,data)


def publish(folder,artifacts,seal="seal.json",extra=None):
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        files={k:store(Path(tmp)/k,x) for k,x in artifacts.items()}
        for k,x in artifacts.items():
            check(read(Path(tmp)/k)==x and not (folder/k).exists(),"invalid or existing artifact")
        for k in artifacts:
            (Path(tmp)/k).rename(folder/k)
        store(folder/seal,dict(FLAGS,files=files,**(extra or {})))


def verify(folder,name="seal.json"):
    data=read(folder/name)
    for k,h in data["files"].items():
        check(Path(k).name==k and hashed(folder/k)==h,"changed artifact "+k)
    return data


def location(phase,run):
    check(re.fullmatch("run[0-9]{2,}",run),"bad ID")
    p=ROOT/"results"/phase/run
    check(p.resolve()==p,"unexpected directory")
    return p


def reduced_env(folder):
    env={k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR"}}
    env.update(HOME=str(folder),USERPROFILE=str(folder),TEMP=str(folder),TMP=str(folder),TMPDIR=str(folder))
    return env


def isolated(module,modules,data):
    files=["phase4_io.py",*modules]
    check(module+".py" in files,"entry missing")
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        w=Path(tmp)
        for k in files:
            check(Path(k).name==k and k.endswith(".py"),"module path")
            with (w/k).open("xb") as f:f.write((ROOT/k).read_bytes())
            check(hashed(w/k)==hashed(ROOT/k),"staging")
        store(w/"input.json",data)
        expected=sorted(files+["input.json"])
        r=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","phase4_io.py",module,*expected],
                         cwd=w,env=reduced_env(w),stdin=subprocess.DEVNULL,capture_output=True,timeout=90)
        check(r.returncode==0,r.stderr.decode()[-800:])
        result=parse(r.stdout)
        check(result["files"]==expected and result["input"]==digest(data),"isolation")
        return result


def worker():
    here=Path.cwd()
    files=sorted(p.name for p in here.iterdir())
    check(files==sys.argv[2:],"unexpected input")
    reads={"phase4_io.py"}
    def audit(name,args):
        if name.startswith(("socket.","subprocess.","sqlite3.connect","os.system")):
            raise PermissionError(name)
        if name=="open" and not isinstance(args[0],int):
            p=Path(os.fsdecode(args[0])).absolute()
            if p.is_relative_to(sys.base_prefix) and not p.is_relative_to(here):
                check(p.is_relative_to(Path(sys.base_prefix)/"Lib"),"runtime path")
                return
            if p.suffix==".pyc" and not p.exists():return
            check(p.parent==here and p.name in files,"unlisted input")
            reads.add(p.name)
    sys.addaudithook(audit)
    sys.path.insert(0,str(here))
    data=read(here/"input.json")
    initial=digest(data)
    result=__import__(sys.argv[1]).predict(data)
    check(initial==digest(data),"mutated input")
    sys.stdout.buffer.write(canonical(dict(FLAGS,files=files,reads=sorted(reads),input=initial,output=result)))


if __name__=="__main__":
    worker()
