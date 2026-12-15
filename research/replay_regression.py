"""3E.2 offline predictions from sealed synthetic receipts. No access to grading labels."""
from hashlib import sha256
from time import perf_counter

from audit_investigation import audit_run, compact, compare_evidence
from investigation import CURRENT, cases, finish
from replay_handoff import read
from replay_policy import remap, revision
from review_response import OLD, OLD_HASH, OUT, archived, checksum, replay_direct, save, verified_features
from semantic_proposal import require
from semantic_transfer import canonical, digest, freeze
from source_meaning import definitions
from source_reader import ROOT, SYNTHETIC, inspect_book

INPUT = ROOT/"v03e2_start/inputs"
RESULT = ROOT/"results/v03e2"
INDEX = "5fbbdc5251061c4b67e9cfdf29b0e36083e7d59c1ae24f8ab1d7ef351a15eab0"
ARMS = ("agent","controlled")
STATES = ("empty","fresh","stale")


def inputs():
    index = OUT/"checksums.json"
    require(checksum(index)==INDEX,"changed archive index")
    files = read(index)
    for name,h in files.items():
        require(checksum(OUT/name)==h,"changed 3E.1 file: "+name)
    return dict(e=OLD_HASH,e1=INDEX,e_count=archived(),e1_count=len(files),
                synthetic=SYNTHETIC,package={p.name:checksum(p) for p in INPUT.glob("*.json")})


def recorded_definition(plan):
    frozen = definitions()
    require(frozen.sha256==plan["definition_sha256"] and canonical(frozen.payload()) in plan["system"]
            and digest([plan["system"],plan["task"]])==plan["prompt_sha256"]
            and plan["workbook_sha256"]==SYNTHETIC,"definition or prompt mismatch")
    return frozen


def scenarios(folder):
    frozen = freeze(read(INPUT/"definitions.json"))
    rows, details = {}, {}
    for case in read(INPUT/"keys.json"):
        try:
            data, log = remap(case["raw"],frozen,"")
            log["output"] = data
        except ValueError as e:
            log = dict(mode="reject",reason=str(e))
        rows[case["case"]] = log["mode"]
        details[case["case"]] = log
    for case in read(INPUT/"revisions.json"):
        require(case["before"]["definition_sha256"]==frozen.sha256,"unexpected fixture definition")
        step = revision(case["before"],case["current"],"v2")
        details[case["case"]] = step
        rows[case["case"]] = step["action"]
    require(len(rows)==30,"scenario coverage")
    save(folder/"decisions.json",details)
    save(folder/"scenarios.json",rows)


def replay_agent(run, evidence, frozen):
    body = run.get("body")
    strict = finish(evidence,body,run["error"])
    mapped = strict
    if not body:
        log = dict(mode="unavailable")
    elif "answer" not in strict:
        log = dict(mode="reject",reason=strict.get("failure"))
    elif strict["answer"].get("status")!="linked":
        log = dict(mode="not_applicable",reason=strict.get("failure"))
    else:
        try:
            data, log = remap(body,frozen,"features")
            if log["mode"]=="exact_name":
                mapped = finish(evidence,canonical(data),run["error"])
        except ValueError as exc:
            log = dict(mode="reject",reason=str(exc))
    return dict(A=strict,B=mapped,conversion=log,body=body,
                body_sha256=sha256(body.encode()).hexdigest() if body else None)


def paired(a,b):
    # audit_run verifies the wire body from the common config, initial data,
    # call IDs, names, arguments and tool data. Only call IDs are omitted here.
    def parts(run):
        return dict(initial=run["initial"],calls=[[x["name"],x["arguments"]] for x in run["attempts"]],
                    tools=[e["output"] for e in run["actions"]])
    x,y = parts(a),parts(b)
    return dict(same_initial=a["events"][0]["request_sha256"]==b["events"][0]["request_sha256"],
                same_last=a["events"][-1]["request_sha256"]==b["events"][-1]["request_sha256"],
                same_tool=x["tools"]==y["tools"],same_except_call_ids=canonical(x)==canonical(y),
                same_body=a["body"]==b["body"])


def receipt(e, context, frozen):
    r = e["row"]
    return dict(obs=r["id"],target=r["cell"],scope=context["purpose"],snapshot=context["snapshot"],
                definition_sha256=frozen.sha256,key=[r[k] for k in ("lot","revision","mark")],
                note=r["note"],text=r["quote"],link=r["status"],document=e["initial"]["source"],
                dependencies=dict(rule=digest(e["rule"]),measurement=digest(e["measurement"]),
                                  links=digest(e["matches"]),workbook=e["sha256"]))


def direct(folder, frozen):
    for i in range(1,4):
        # Checks the historical batch, raw final messages, prompt IDs and source.
        rows, trace = replay_direct(i)
        log = read(OLD/f"e2-{i}.log.json")
        require(log["definition_sha256"]==frozen.sha256,"different direct batch")
        save(folder/f"A-direct-{i}.json",dict(mode="replay",sha256=SYNTHETIC,rows=rows))
        by_id = {r["id"]:r for r in rows}
        for event, item in zip(trace,log["responses"]):
            row = by_id[item["id"]]
            row.pop("features",None)
            event["body"] = item["response"]
            try:
                data, event["conversion"] = remap(item["response"],frozen,"")
                row["features"],event["B"] = verified_features(frozen,row,data)
            except (ValueError,KeyError,TypeError) as exc:
                event["B_failure"] = str(exc)
        save(folder/f"direct-{i}.json",trace)
        save(folder/f"B-direct-{i}.json",dict(mode="replay",sha256=SYNTHETIC,rows=rows))


def one(arm, trial, ctx, prior, current, config, frozen, checks):
    name = f"{arm}-{trial['trial']}.json"
    run = read(OUT/"r3"/name)
    audit_run(ctx,config,run,current,arm=="controlled")
    evidence = run["evidence"]
    check = checks.get(name)
    if check:
        require(arm=="controlled" and not evidence and not run["attempts"] and check["reads"]==1
                and check["evidence"]==current,"invalid archived recheck")
        evidence = check["evidence"]
    change = None
    if "held" in ctx:
        held = ctx["held"]
        require(held["proof"]==digest(prior) and held["row"]==prior["row"],"invalid history")
        # Offline comparison does not supply missing evidence to either replay.
        change = revision(receipt(prior,held,frozen),receipt(current,ctx,frozen),CURRENT)
        if change["action"]!="revalidate":
            evidence = None
    log = replay_agent(run,evidence,frozen)
    require(log["A"]==(check or run)["final"],"strict replay diverged")
    log.update(source=name,sha256=checksum(OUT/"r3"/name),observation=ctx["id"],condition=trial["initial"],
               source_status=current["row"]["status"],
               finish=run["events"][-1]["finish"],attempts=run["attempts"],definition=frozen.sha256,
               initial_hash=run["events"][0]["request_sha256"],last_hash=run["events"][-1]["request_sha256"],
               tool_hash=digest([a["output"] for a in run["actions"]]),revision=change,
               evidence_sha256=digest(evidence) if evidence else None,guard=bool(check),
               reads=run["reads"],reuse=sum(a["kind"]=="reuse" for a in run["actions"]))
    for mode in ("A","B"):
        final = log[mode]
        replay = dict(run,evidence=evidence,final=final,reads=run["reads"]+int(bool(check)))
        ok = compare_evidence(replay,current)
        log[mode] = dict(final,action=compact(trial,replay,ok))
    return run,log


def predictions(folder):
    before = inputs()
    start = perf_counter()
    folder.mkdir(exist_ok=False)
    config = read(OUT/"r3/plan.json")
    frozen = recorded_definition(config)
    scenarios(folder)
    direct(folder,frozen)
    proofs = {e["row"]["id"]:e for e in inspect_book()}
    checks = read(OUT/"rechecks.json")["records"]
    traces = {arm:{} for arm in ARMS}
    pairs = {}
    for trial,ctx,prior in cases():
        runs = []
        for arm in ARMS:
            run,record = one(arm,trial,ctx,prior,proofs[ctx["id"]],config,frozen,checks)
            traces[arm][trial["trial"]] = record
            runs.append(run)
        pairs[trial["trial"]] = paired(*runs)
    save(folder/"paired.json",pairs)
    for arm,trials in traces.items():
        save(folder/f"{arm}.json",trials)
        for mode in ("A","B"):
            save(folder/f"{mode}-{arm}-actions.json",dict(rows=[t[mode]["action"] for t in trials.values()]))
            for cond in STATES:
                rows = []
                for t in trials.values():
                    if t["condition"]!=cond:
                        continue
                    row = proofs[t["observation"]]["row"].copy()
                    result = t[mode]
                    if not result["action"]["evidence_ok"]:
                        row.update(status="error",note=None,quote=None)
                    elif "features" in result:
                        row["features"] = result["features"]
                    rows.append(row)
                present = {r["id"] for r in rows}
                rows.extend(dict(id=k,status="not_in_trial") for k in proofs if k not in present)
                save(folder/f"{mode}-{arm}-{cond}.json",dict(mode=arm,sha256=SYNTHETIC,rows=rows))
    elapsed = perf_counter()-start
    require(before==inputs(),"inputs changed")
    save(folder/"manifest.json",dict(inputs=before,definition=frozen.payload(),definition_sha256=frozen.sha256,
         key_policy="3E.2-exact-name-1",direct_batches=3,agent_batches=1,
         replay_seconds=elapsed,inferences=0,files={p.name:checksum(p) for p in sorted(folder.glob("*.json"))}))


if __name__=="__main__":
    predictions(RESULT)
