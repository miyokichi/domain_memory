"""Manual synthetic checks before the separate, later sheet is opened."""
import argparse
from pathlib import Path
import sys

from offline import WORK, ROOT, checksum, read, write_once

sys.path.insert(0, str(ROOT))
from scripts.business import database
from scripts.discovery.common import decode, digest, encode, require
from scripts.discovery.domain import Domain
from scripts.discovery.mcp import invoke

LAB = WORK / "new"
HERE = Path(__file__).resolve().parent


def verify(dm, examples):
    for check in examples:
        info = dm.review()
        result = dm.verify_example(info["version"], info["token"], check["input"], check["expected"])
        require(result["matched"], "operator_mismatch", encode(result))
    current = dm.review()
    dm.adopt(current["version"], current["token"])
    return digest(dm.inspect()["active"])


def assist(key, change):
    folder = LAB / key
    dm = Domain(database(LAB / "db", key))
    require(not dm.inspect()["active"] and len(dm.inspect()["sources"]) <= 2, "already_exposed")
    previous = dm.review()
    arg = previous["arguments"]
    require(set(change) <= {"reason", "sql", "tests", "claim", "scope", "min_items"}, "bad_edit")
    arg["reason"] = change["reason"]
    if "tests" in change:
        arg["tests"] = change["tests"]
    if "claim" in change:
        arg["model"]["rules"][0]["claim"] = change["claim"]
    for name in ("sql", "scope", "min_items"):
        if name in change:
            arg["model"][name] = change[name]
    result = invoke(dm, "propose_model", arg)
    print(result)
    require(result["status"] == "candidate", "assisted_candidate_failed")
    write_once(folder / "assisted.json", {"arguments": arg, "before": previous["version"], "edit": change})


def approve(key, examples):
    folder = LAB / key
    dm = Domain(database(LAB / "db", key))
    stage = next(s for s in ("assisted", "typed", "corrected", "compose") if (folder / f"{s}.json").exists())
    proposed = read(folder / f"{stage}.json")
    require(dm.review()["arguments"] == proposed["arguments"] and dm.review()["report"]["passed"],
            "wrong_proposal")
    require(not dm.inspect()["active"] and len(dm.inspect()["sources"]) <= 2, "already_exposed")
    receipt = dict(active=verify(dm, examples), examples=examples, stage=stage)
    write_once(folder / "approved.json", receipt)
    print(key, receipt["active"])


def propose(key):
    folder = LAB / key
    approved = read(folder / "approved.json")
    dm = Domain(database(LAB / "db", key))
    active = dm.inspect()["active"]
    require(digest(active) == approved["active"], "unapproved")
    path = folder / "incoming.json"
    require(checksum(path) == read(folder / "seal.json")["incoming"], "changed_sheet")
    src = dm.source("次の伝票.csv", read(path))["id"]
    view = invoke(dm, "run_table", dict(source=src, version=active["id"], suggest=True))
    require(view["status"] in ("needs_mapping", "awaiting_mapping"), "runs_before_review")
    write_once(folder / "selection.json", {"status": view["status"], "binding": view["binding"]})
    print(key, encode({k: view[k] for k in ("headers", "binding", "missing", "status") if k in view}))


def execute(dm, view):
    current = dm.review_mapping(view["id"])
    batch = dm.confirm_mapping(current["id"], current["token"])
    return [dict(key=r["key"], result=r["output"]["result"], status=r["status"]) for r in batch["runs"]]


def forecast(key, replacement=None):
    folder = LAB / key
    selection = read(folder / "selection.json")
    dm = Domain(database(LAB / "db", key))
    if replacement:
        view = dm.run_table(**replacement)
    else:
        view = dm.review_mapping()
        require(view["binding"] == selection["binding"], "stale_binding")
    data = dict(binding=view["binding"], assisted=bool(replacement), rows=execute(dm, view))
    write_once(folder / "decisions.json", data)
    write_once(folder / "fixed.json", digest(data))
    print(key, digest(data), len(data["rows"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["assist", "approve", "propose", "forecast"])
    parser.add_argument("key", choices=tuple("klm"))
    parser.add_argument("--fix", action="store_true")
    args = parser.parse_args()
    if args.mode == "assist":
        assist(args.key, decode(sys.stdin.buffer.read()))
    elif args.mode == "approve":
        approve(args.key, decode(sys.stdin.buffer.read()))
    elif args.mode == "propose":
        propose(args.key)
    else:
        forecast(args.key, decode(sys.stdin.buffer.read()) if args.fix else None)
