"""Phase 3E.1 final message decoding and offline R1 replay."""
from hashlib import sha256
import json
import re

from replay_handoff import read
from semantic_proposal import decode, require
from semantic_transfer import digest
from source_meaning import definitions, prompt_hash, transfer, PROMPT, VERSION
from source_reader import ROOT, SYNTHETIC, inspect_book

OLD = ROOT / "results/v03e-live-01"
OUT = ROOT / "results/v03e1"
OLD_HASH = "8dbbc4d63ff0f22300ec95af06cb5a6bbdfaf58fecc1cd7522da4689230da364"
FENCE = re.compile(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", re.S)


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, data):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
        f.write("\n")
    return checksum(path)


def archived():
    index = OLD / "checksums.json"
    require(checksum(index) == OLD_HASH, "original index changed")
    files = read(index)
    for name, h in files.items():
        require(checksum(OLD / name) == h, "original archive changed: " + name)
    return len(files)


def normalize(raw):
    require(isinstance(raw, str) and raw.strip(" \t\r\n"), "empty final message")
    text = raw.strip(" \t\r\n")
    fence = FENCE.fullmatch(text)
    body = fence[1] if fence else text
    obj = decode(body)  # duplicate keys and non-object roots are rejected by B3
    # digest uses allow_nan=False, including floats which overflowed while parsing.
    return obj, dict(method="single_fence" if fence else "plain",
                     raw_sha256=sha256(raw.encode()).hexdigest(),
                     body_sha256=sha256(body.encode()).hexdigest(), object_sha256=digest(obj))


def verified_features(frozen, row, response):
    values = transfer(frozen, row, lambda _:response)
    features = {v["attribute"]:[v["status"], v["value"], v["span"][0] if v["span"] else None]
                for v in values}
    return features, values


def replay_direct(number):
    log = read(OLD / f"e2-{number}.log.json")
    original = OLD / f"e2-{number}.json"
    frozen = definitions()
    require(log["workbook_sha256"] == SYNTHETIC and log["definition"] == frozen.version
            and log["definition_sha256"] == frozen.sha256 and log["prompt_version"] == VERSION
            and log["prompt_hash"] == digest(PROMPT) and checksum(original) == log["prediction_sha256"],
            "changed experiment")
    rows = [e["row"] for e in inspect_book()]
    prior = read(original)["rows"]
    require(rows == [{k:v for k,v in r.items() if k!="features"} for r in prior], "source mismatch")
    linked = [r for r in rows if r["status"]=="linked"]
    require(len(linked)==len(log["events"])==len(log["responses"]), "missing response")
    trace = []
    for row, event, record in zip(linked, log["events"], log["responses"]):
        msg = record["response"]
        require(record["id"] == row["id"] and event["http"] == 200 and event["finish"]=="stop"
                and digest(msg)==record["response_sha256"] and record["definition_sha256"]==frozen.sha256
                and prompt_hash(dict(frozen.payload(),text=row["quote"]))==record["prompt_sha256"],
                "message does not belong to this prompt")
        audit = dict(id=row["id"], response_sha256=record["response_sha256"])
        trace.append(audit)
        try:
            obj, info = normalize(msg)
            audit.update(info)
            row["features"], audit["verified"] = verified_features(frozen, row, obj)
        except (ValueError, KeyError, TypeError) as exc:
            audit["error"] = str(exc)
    return rows, trace


def replay_all(folder):
    folder.mkdir(parents=True, exist_ok=False)
    count = archived()
    runs = []
    for i in range(1,4):
        rows, trace = replay_direct(i)
        h = save(folder / f"trial-{i}.json", dict(mode="replay",sha256=SYNTHETIC,rows=rows))
        runs.append(dict(trial=i, trace=trace, prediction_sha256=h))
    return save(folder / "manifest.json", dict(original=OLD_HASH, files=count, model_calls=0, runs=runs))


if __name__ == "__main__":
    replay_all(OUT / "r1")
