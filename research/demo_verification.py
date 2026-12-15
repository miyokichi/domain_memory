"""Phase 3G offline controller. Prediction and grading run separately."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from discovery_trial import decode, require
from expansion import digest, fact, qualify
from demo_scope import checksum, copy_new, read, save

ROOT = Path(__file__).resolve().parent
KIT = ROOT/"v03g_start"
F = ROOT/"v03f3_start"
FOLLOW = ROOT/"results/v03f3/followup01"
FIRST = ROOT/"results/v03f3/live01"
OUT = ROOT/"results/v03g/run01"
WORKER = ("verification_worker.py","verification.py","concept_scope.py","expansion.py",
          "discovery_trial.py","semantic_transfer.py","semantic_proposal.py","context_diff.py")
SERVICE = "verification_answers.py"
ARCHIVE_PIN = "744b9fd49170ad10e093560c250a4ae0a634451d0f8a325eb7f83c139dcb144e"
FIRST_PIN = "c86e702896ddfa27aff7e9a2e882b3c867312e6af8203d820329c9aca6e48a21"


def pinned(path,h):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest()==h,"archive changed: "+path.name)
    return json.loads(raw)


def archived(folder=FOLLOW,first=FIRST):
    seals = pinned(folder/"checksums.json",ARCHIVE_PIN)
    initial = pinned(first/"checksums.json",FIRST_PIN)
    def get(name):
        return pinned(folder/(name+".json"),seals[name+".json"])
    def past(name):
        return pinned(first/(name+".json"),initial[name+".json"])
    hashes = get("config")["config"]["kit"]
    def source(name):
        return pinned(F/name,hashes[name])
    frozen, mapping, memory = get("frozen"),get("mapping"),get("memory")
    bundle = get("bundle")
    require(memory["frozen"]==frozen and memory["version"]==digest(frozen)
            and frozen["mapping_sha256"]==seals["mapping.json"],"version mismatch")
    for n,k in ((20,"old"),(21,"new")):
        event = get(f"response-{n}")["response"]
        require(event["request_sha256"]==get(f"attempt-{n}")["sha256"]
                and decode(event["body"])["predictions"]==bundle[k],"matrix mismatch")
    original = past("response-01")["response"]["body"]
    require(sha256(original.encode()).hexdigest()==mapping["body_sha256"] and
            mapping["mapping"]["source_sha256"]==initial["response-01.json"],"mapping provenance")
    rows = decode(original)["hypotheses"]
    bindings = mapping["mapping"]["bindings"]
    require(len(rows)==len(bindings)==len(frozen["rules"]),"missing binding")
    for r,b,h in zip(rows,bindings,frozen["rules"]):
        require(r["id"]==b["model_label"] and dict(r,id=b["local_id"])==h,"binding mismatch")
    facts,citations = bundle["facts"],past("citations")
    require(facts==past("bundle")["facts"] and digest(facts)==mapping["facts_sha256"]
            and len(facts)==18 and facts["h6"]["status"]=="partial","facts mismatch")
    for n,note in enumerate(source("inputs/notes.json"),2):
        k = note["id"]
        row,spans = fact(decode(past(f"response-{n:02}")["response"]["body"]),note)
        require(facts[k]==row and citations[k]==dict(note=note,session=n,spans=spans),"bad citation")
    old = bundle["old"]
    probes = frozen["probes"]
    start = qualify(old,frozen["targets"],probes)["start"]
    require(start==bundle["plan"]["start"]==sorted(bundle["new"]),"initial pool mismatch")
    extra = source("inputs/new_cards.json")
    symbols = {**frozen["seed"]["symbols"],**source("inputs/probes.json")["symbols"],**extra["symbols"]}
    cards = {**{r["id"]:r["methods"] for r in frozen["seed"]["records"]},**probes,**extra["cards"]}
    votes = {h:{q:old[h][q] for q in probes} for h in start}
    data = dict(pool=dict(votes=votes,probes=probes,transfer=bundle["new"]),old=old,
                facts=facts,citations=citations,cards=cards,symbols=symbols,
                mapping=mapping,parent=seals["manifest.json"],source=ARCHIVE_PIN)
    require(bundle["plan"]==get("plan"),"plan mismatch")
    pinned(F/"review/answers.json",hashes["review/answers.json"])
    return data,bundle["plan"],get("outputs"),memory


def baseline_check(rows,plan,outputs,memory):
    require(len(rows)==len(plan["branches"])==3,"missing branches")
    for w,expected in plan["branches"].items():
        row = rows["split/2/"+w]
        log = [{k:e[k] for k in ("q","answer","remaining")} for e in row["log"]]
        saved = memory["branches"][w]
        require(log==expected["log"] and row["remaining"]==expected["remaining"]
                and row["remaining"]==saved["snapshot"]["remaining"]
                and [(r["q"],r["answer"]) for r in log]==[(r["q"],r["answer"]) for r in saved["events"]],
                "split/2 history mismatch")
        require(row["observations"]==outputs["after"][w],"observation mismatch")
        for k,v in row["transfer"].items():
            require(v in ("include","exclude","hold"),"bad vote")


def isolated(mode,data,folder):
    """Two isolated working directories. The answer service exposes one requested vote."""
    src = (F/"review/answers.json" if mode in ("baseline","archive") else KIT/"review/branches.json")
    with TemporaryDirectory(dir=ROOT) as a,TemporaryDirectory(dir=ROOT) as b:
        work,service = Path(a),Path(b)
        for name in WORKER:
            copy_new(ROOT/name,work/name)
        save(work/"input.json",data)
        copy_new(ROOT/SERVICE,service/SERVICE)
        copy_new(src,service/"answers.json")
        env = {k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR")}
        cmd = [sys.executable,"-I","-B","-S","-X","utf8"]
        with subprocess.Popen(cmd+[SERVICE,mode],cwd=service,env=env,
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE) as responder:
            try:
                subprocess.run(cmd+[WORKER[0],mode,*WORKER,"input.json"],cwd=work,env=env,
                               stdin=responder.stdout,stdout=responder.stdin,timeout=100,check=True)
            finally:
                responder.stdin.close()
                responder.stdout.close()
            require(responder.wait(timeout=10)==0,"answer service failed")
        for p in work.glob("*.json"):
            if p.name!="input.json":
                copy_new(p,folder/p.name)
        require(checksum(src)==checksum(service/"answers.json") and
                all(checksum(ROOT/k)==checksum(work/k) for k in WORKER),"source changed")


def dependencies():
    files = [ROOT/k for k in (*WORKER,SERVICE,"demo_verification.py")]
    files += [KIT/k for k in ("inputs/pool.json","inputs/cases.json","review/branches.json","START_3G.md")]
    return {p.relative_to(ROOT).as_posix():checksum(p) for p in files}


def simulate(folder):
    require(folder.resolve()==folder and folder.is_relative_to(ROOT),"bad path")
    folder.mkdir(parents=True,exist_ok=False)
    deps = dependencies()
    try:
        data,plan,outputs,memory = archived()
        isolated("baseline",data,folder)
        base = read(folder/"baseline.json")
        baseline_check(base,plan,outputs,memory)
        for row in base.values():
            for k,v in row["transfer"].items():
                predictions = [data["pool"]["transfer"][h][k] for h in row["remaining"]]
                require(predictions==[v],"baseline transfer mismatch")
        save(folder/"archive_inputs.json",data)
        isolated("archive",data,folder)
        rows = read(folder/"archive.json")
        require(all(rows[k]==r for k,r in base.items()),"replay changed")
        require(all(rows["split/0/"+w]["observations"]==outputs["before"]
                    for w in plan["branches"]),"before mismatch")
        require(archived()==(data,plan,outputs,memory),"archive changed")
        status = dict(verified=True,parent=ARCHIVE_PIN,initial=FIRST_PIN)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        status = dict(verified=False,reason=str(exc))
    pool = read(KIT/"inputs/pool.json")
    synthetic = dict(read(KIT/"inputs/cases.json"),pool=pool,
                     bridge_source="v03g_start/START_3G.md#G3",bridge_sha256=deps["v03g_start/START_3G.md"],
                     case_sha256=deps["v03g_start/inputs/cases.json"])
    save(folder/"synthetic_inputs.json",synthetic)
    isolated("synthetic",synthetic,folder)
    isolated("stress",dict(pool={k:pool[k] for k in ("probes","votes")}),folder)
    require(deps==dependencies(),"changed experiment inputs")
    files = {p.name:checksum(p) for p in folder.glob("*.json")}
    save(folder/"manifest.json",dict(archive=status,files=files,dependencies=deps,
                                    predictor_files=[*WORKER,"input.json"],can_publish=False,can_decide=False))
    return status


if __name__=="__main__":
    if sys.argv[1:]==["--verify"]:
        with TemporaryDirectory(dir=ROOT) as tmp:
            print(simulate(Path(tmp)/"replay"))
            require(read(Path(tmp)/"replay/manifest.json")==read(OUT/"manifest.json"),"replay mismatch")
            for k,h in read(OUT/"manifest.json")["files"].items():
                require(checksum(OUT/k)==h,"result changed")
            print("Byte-identical predictions without scoring files")
    else:
        require(not sys.argv[1:],"unexpected arguments")
        print(simulate(OUT))
