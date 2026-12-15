"""Offline secondary analysis. Strip only a single outer JSON fence; no word corrections."""
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from grade import HERE, read, save, independent, detail, checksum, require, SYNTHETIC
from source_meaning import transfer, definitions, prompt_hash
from source_reader import inspect_book
from semantic_transfer import digest
from semantic_proposal import decode


def unquote(text):
    match = re.fullmatch(r"\s*```(?:json)?\s*\n(.*?)\n\s*```\s*", text, re.DOTALL | re.IGNORECASE)
    return (match[1], True) if match else (text, False)


def replay(name):
    frozen = definitions()
    rows = [e["row"] for e in inspect_book()]
    converted, failures, checks = [], {}, []
    if name.startswith("e2"):
        log = read(HERE / (name + ".log.json"))
        require(checksum(HERE / (name + ".json")) == log["prediction_sha256"], "changed predictions")
        stored = {e["id"]:e for e in log["responses"]}
    else:
        index = read(HERE / "e3-index.json")
        require(all(checksum(HERE / n)==h for n,h in index), "changed runs")
        stored = {r["initial"]["id"]:r for n,h in index if not (r:=read(HERE / n))["control"]}
    for r in rows:
        oid = r["id"]
        linked = r["status"]=="linked"
        if name.startswith("e2") and not linked:
            continue
        item = stored[oid]
        agent = name=="e3"
        if not agent and "response" in item:
            require(digest(item["response"]) == item["response_sha256"]
                    and prompt_hash(dict(frozen.payload(),text=r["quote"])) == item["prompt_sha256"],
                    "unmatched original prompt")
        citation_ok = False
        try:
            raw, changed = unquote(item["final" if agent else "response"])
            if changed:
                converted.append(oid)
            obj = decode(raw)
            if agent:
                require(item["retrieved"]==r and all(obj[k]==r[k] for k in ("note","quote","status")),
                        "unverified agent citation")
                citation_ok = True
                if not linked:
                    continue
                obj = obj["features"]
            values = transfer(frozen, r, lambda _:obj)
            r["features"] = {v["attribute"]:[v["status"],v["value"],v["span"][0] if v["span"] else None]
                             for v in values}
            checks.append(dict(id=oid, validated=values))
        except (ValueError,KeyError,TypeError) as exc:
            failures[oid] = str(exc)
            if agent and not citation_ok:
                r.update(status="error",quote=None,note=None)
    prefix = name + "-replay"
    save(prefix+".json",dict(mode="offline_replay",sha256=SYNTHETIC,rows=rows))
    path = HERE / (prefix+".json")
    h = checksum(path)
    save(prefix+".log.json",dict(source=name,model_calls=0,converted=converted,
                                  failures=failures,verified=checks,prediction_sha256=h))
    s = detail(rows,independent(path,h),failures)
    save(prefix+".scores.json",s)
    print(name, len(converted), s["matched_total"], failures, s["errors"])


if __name__=="__main__":
    for name in sys.argv[1:]:
        replay(name)
