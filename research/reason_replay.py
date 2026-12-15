"""3F.1: replay only. A is the original validator. No grade or answer files here."""
from hashlib import sha256

from demo_discovery import ARMS, BASE, ROOT, TRANSFER, checksum, locked, read, records, save
from discovery_trial import attributes, require, response, span, text, transfer
from live3f_audit import verify as verify_session

LIVE = BASE/"live01"
PACK = ROOT/"v03f1_start"
OUT = ROOT/"results/v03f1/replay01"
INDEX = "3ef90b929249f66992f6ddcedd172b2c6d28efc25a4d57890496252c17a9c21a"
FIXTURE = "9e097c53a7cc1c3864badfd44ca357e4ca29d8e5b199e1401917154152ee5a80"
MODES = "ABCD"


def reason_kind(row):
    if "reason" not in row:
        return "absent"
    reason = row["reason"]
    if reason is None:
        return "null"
    if not isinstance(reason,str):
        return "wrong_type"
    return "nonempty" if text(reason) else "blank"


def validate_row(source, key, vocab, row, mode):
    fields = {"obs","attribute","status","value","ref"}
    require(fields<=row.keys()<=fields|{"reason","quote_start"},"row fields")
    state = row["status"]
    require(state in ("known","novel","unknown"),"unsupported status")
    kind = reason_kind(row)
    optional = state!="unknown" and ((mode!="A" and kind=="null") or
                                     (mode in ("C","D") and kind=="absent"))
    require(kind=="nonempty" or optional,"reason_"+kind)
    if state=="unknown":
        require(row["ref"] is None and row["value"] is None and "quote_start" not in row,
                "unsupported assertion")
        citation = None
    else:
        require(row["ref"]==source["ref"],"wrong reference")
        citation = span(source["text"],row)
        require(state==("known" if row["value"] in vocab else "novel"),"vocabulary mismatch")
    return dict(obs=source["obs"],attribute=key,status=state,value=row["value"],ref=row["ref"],
                span=citation,reason=row.get("reason"))


def failure(obs,key,code):
    return dict(obs=obs,attribute=key,status="error",value=None,ref=None,span=None,reason=code)


def replay(source, definitions, event, mode, dependencies=()):
    """Keep the original raw reasons. Only C/D project missing reasons to JSON null."""
    require(mode in tuple(MODES),"invalid mode")
    vocab = {d["temporary_id"]:d["vocabulary"] for d in definitions}
    original = transfer(source,definitions,event) if mode=="A" else None
    try:
        require(not event.get("error"),"transport error")
        batch = response(event,"rows")
        mapping,ids = attributes(batch,definitions)
        require(all(r.get("obs")==source["obs"] for r in batch),"wrong observation")
    except (KeyError,ValueError,TypeError) as exc:
        result = original or dict(state="invalid",error=str(exc),mapping=None,
            rows=[failure(source["obs"],k,"shared: "+str(exc)) for k in vocab])
        return dict(result,shared=str(exc),raw={},violations={},collateral=[])

    raw, valid, violations = {}, {}, {}
    for row in batch:
        key = ids[row["attribute"]]
        raw[key] = dict(row=row,reason_kind=reason_kind(row))
        try:
            valid[key] = validate_row(source,key,vocab[key],row,mode)
        except (KeyError,ValueError,TypeError) as exc:
            violations[key] = str(exc)
    blocked = set(violations)
    if mode!="D" and blocked:
        blocked = set(vocab)
    elif blocked and dependencies:
        groups = [set(group) for group in dependencies]
        require(all(g<=vocab.keys() for g in groups),"unknown dependency")
        while True:
            before = len(blocked)
            for group in groups:
                if blocked & group:
                    blocked.update(group)
            if before==len(blocked):
                break
    if original is not None:
        result = original
    else:
        rows = [failure(source["obs"],k,violations.get(k,"related row failed"))
                if k in blocked else valid[k] for k in raw]
        state = "ok" if not blocked else ("invalid" if len(blocked)==len(raw) else "partial")
        result = dict(state=state,mapping=mapping,rows=rows)
    return dict(result,raw=raw,violations=violations,collateral=sorted(blocked-violations.keys()))


def scenarios():
    spec = locked(PACK/"inputs/contracts.json",FIXTURE)
    definitions = spec["definitions"]
    actions = {}
    for case in spec["cases"]:
        require(case["id"] not in actions,"duplicate test")
        modes = actions[case["id"]] = {}
        for mode in MODES:
            result = replay(case["source"],definitions,dict(body=case["raw"],finish="stop"),mode)
            by_id = {r["attribute"]:r["status"] for r in result["rows"]}
            modes[mode] = [by_id[d["temporary_id"]] for d in definitions]
    require(len(actions)==32,"scenario coverage")
    return actions


def predict(folder):
    folder = folder.resolve()
    require(folder.is_relative_to(ROOT),"outside project")
    folder.mkdir(parents=True,exist_ok=False)
    index = locked(LIVE/"checksums.json",INDEX)
    require(checksum(LIVE/"manifest.json")==index["manifest.json"],"archive changed")
    audit = verify_session()  # Only the sealed requests, predictions and responses.
    require(audit["inferences"]==33,"session coverage")
    pack = locked(LIVE/"frozen.json",index["frozen.json"])
    cfg = locked(LIVE/"plan.json",index["plan.json"])
    require(pack["version"]==cfg["version"]=="3F-live01","wrong batch")
    records_by_obs = {r["obs"]:r for r in records("transfer")}
    events = []
    for check in audit["events"][1:]:
        name = f"response-{check['session']:02}.json"
        record = locked(LIVE/name,index[name])
        event = record["response"]
        require(event["model"]==cfg["model"] and event["finish"]=="stop" and text(event["body"]),
                "unreplayable: "+name)
        events.append((check,record,dict(source=name,source_sha256=index[name],session=check["session"],
                      body_sha256=sha256(event["body"].encode()).hexdigest(),
                      request_sha256=check["sha256"],arm=check["arm"],obs=check["obs"])))
    hashes = {}
    for mode in MODES:
        predictions = {arm:[] for arm in ARMS}
        trace = []
        for check,record,meta in events:
            src = records_by_obs[check["obs"]]
            outcome = replay(src,pack["definitions"],record["response"],mode)
            if mode=="A":
                require(all(outcome[k]==v for k,v in record["result"].items()),
                        "original validation divergence: "+meta["source"])
            predictions[check["arm"]].extend(outcome["rows"])
            trace.append(dict(meta,**outcome))
        for arm,rows in predictions.items():
            name = f"{mode}-{arm}.json"
            obj = dict(arm=arm,frozen_sha256=index["frozen.json"],transfer_sha256=TRANSFER,rows=rows)
            hashes[name] = save(folder/name,obj)
            if mode=="A":
                require(hashes[name]==index[arm+".json"],"original prediction bytes differ")
        hashes[mode+"-audit.json"] = save(folder/(mode+"-audit.json"),trace)
    hashes["contracts.json"] = save(folder/"contracts.json",scenarios())
    save(folder/"manifest.json",dict(files=hashes,model=cfg["model"],version=pack["version"],
         source_index=INDEX,discovery_sha256=index["response-01.json"],transfer_sha256=TRANSFER,
         frozen_sha256=index["frozen.json"],contracts_sha256=FIXTURE,replay_code=checksum(ROOT/"reason_replay.py"),
         replayed=len(events),inferences=0))


if __name__=="__main__":
    predict(OUT)
