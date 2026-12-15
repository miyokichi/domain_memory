"""DM-4D-1.0. One-way release envelope adapter. No predictor or scorer imports."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
RUN = Path("results/v04d/run01")
PATHS = {"t":("v04d_start/holdout/t1.txt","v04d_start/transfer/t1.txt"),
         "s":("v04d_start/scoring/s1.txt","v04d_start/scoring/s1_body.txt")}
SEAL = "r0_adapter_seal.json"
TEST = "tests/test_r0_adapter_4d.py"
FLAGS = dict(synthetic=True,shadow=True,can_publish=False,can_decide=False)
T1 = "84795c73951778e2a86927a826fc28a6be08149248314629a05cb48514b24a17"
S0 = "6d0d137402e941cd57242f08ad1f50a4a1b3211afde8559e7a13de06e8eeb4f6"
FIT = "873264901b01efe15b21a97c4cad628597043951973e0150d7afdc8ea2bfa023"
PREDICTOR = "372905a42b48a7785e50e70faabc94fa11504085ca69936abdb3b28f19dee7d7"


def require(condition):
    if not condition:
        raise ValueError("contract rejected")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),
                      allow_nan=False).encode("utf8")+b"\n"


def exact(path,pin):
    require(re.fullmatch("[a-f0-9]{64}",pin or ""))
    require(path.resolve()==path.absolute() and path.is_file() and path.stat().st_nlink==1)
    data = path.read_bytes()
    require(sha(data)==pin)
    return data


def sealed(path,pin):
    data = exact(path,pin)
    value = json.loads(data)
    require(encode(value)==data)
    return value


def vacant(path):
    if os.path.lexists(path):
        raise FileExistsError("occupied")
    require(path.resolve()==path.absolute())


def create(path,data):
    vacant(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        part = Path(tmp)/"part"
        with part.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if os.name=="nt":
            part.rename(path)  # Never replaces another file on Windows.
        else:
            os.link(part,path)
    exact(path,sha(data))


def unwrap(raw,mode):
    require(mode in PATHS and raw.isascii() and b"\r" not in raw and raw.endswith(b"\n"))
    header,_,body = raw.partition(b"\n")
    require(re.fullmatch(mode.encode()+rb" [!-~]+",header))
    lines = body[:-1].split(b"\n")
    require(len(lines)==22 and all(line.strip() for line in lines))
    return body  # No field parsing, whitespace stripping, re-encoding or new line endings.


def prediction_gate(run,pin):
    seal = sealed(run/"prediction_seal.json",pin)
    require(all(seal[k] is v for k,v in FLAGS.items()) and seal["prediction_exited"] is True
            and seal["program"]==T1 and seal["fit_sha256"]==FIT and seal["s0_sha256"]==S0
            and seal["rows"]==660 and seal["cases"]==22)
    def linked(name,expected):
        require(seal["files"][name]==expected)
        return sealed(run/name,expected)
    sources = linked("transfer/source_seal.json",seal["parent"])
    manifest = linked("transfer/bundle/manifest.json",seal["manifest_sha256"])
    require(sources["parent"]==T1 and manifest["prediction_exited"] is True
            and manifest["fit_sha256"]==FIT and manifest["program_sha256"]==S0)
    name = "transfer/bundle/predictions.json"
    require(seal["files"][name]==manifest["files"]["predictions.json"])
    exact(run/name,seal["files"][name])


def adapt(root,mode,input_pin,program_pin,prediction_pin):
    run = root/RUN
    if mode=="s":
        prediction_gate(run,prediction_pin)
    else:
        require(mode=="t" and prediction_pin is None)
    source,target = (root/p for p in PATHS[mode])
    receipt = run/(mode+"1_normalization.json")
    vacant(receipt)
    vacant(target)
    body = unwrap(exact(source,input_pin),mode)
    record = dict(FLAGS,mode=mode,program_sha256=program_pin,prediction_seal_sha256=prediction_pin,
                  input_sha256=input_pin,normalized_sha256=sha(body),rows=22,
                  conversion="drop first LF-terminated line only")
    create(target,body)
    exact(source,input_pin)
    create(receipt,encode(record))
    return record


def program():
    run = ROOT/RUN
    pins = {"fit_seal.json":FIT,"prediction_code.json":PREDICTOR,
            "s0_program_seal.json":S0,"t1_program_seal.json":T1}
    for name,h in pins.items():
        exact(run/name,h)
    for name,pin in [("t1_program_seal.json",T1),("s0_program_seal.json",S0)]:
        for file,h in sealed(run/name,pin)["dependencies"].items():
            exact(ROOT/file,h)
    return dict(FLAGS,protocol="DM-4D-1.0",paths=PATHS,parents=pins,
                dependencies={p:sha((ROOT/p).read_bytes()) for p in ("r0_adapter_4d.py",TEST)},
                tests_passed=7,rows=22,external_requests=0,standard_library_only=True)


def main():
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.flags.utf8_mode)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("mode",choices=("prepare","verify","t1","s1"))
    parser.add_argument("--program-sha256")
    parser.add_argument("--input-sha256")
    parser.add_argument("--prediction-sha256")
    args = parser.parse_args()
    path = ROOT/RUN/SEAL
    if args.mode=="prepare":
        require(args.program_sha256 is args.input_sha256 is args.prediction_sha256 is None)
        vacant(path)
        before = encode(program())
        env = {k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR")}
        result = subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",TEST],cwd=ROOT,
                                env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=60)
        require(result.returncode==0 and b"Ran 7 tests in " in result.stderr
                and result.stderr.strip().endswith(b"OK") and before==encode(program()))
        create(path,before)
        print("prepared",sha(before))
        return
    require(exact(path,args.program_sha256)==encode(program()))
    if args.mode=="verify":
        require(args.input_sha256 is args.prediction_sha256 is None)
        print("verified",args.program_sha256)
        return
    result = adapt(ROOT,args.mode[0],args.input_sha256,args.program_sha256,args.prediction_sha256)
    print("rows",result["rows"],"normalized_sha256",result["normalized_sha256"],
          "receipt_sha256",sha(encode(result)))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("stopped",type(exc).__name__,file=sys.stderr)
        sys.exit(1)
