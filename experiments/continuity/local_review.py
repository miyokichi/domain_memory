"""Local synthetic operator. This program has no provider and never reads the incoming table."""
import argparse
import sys

from offline import ROOT, WORK, write_once
sys.path.insert(0, str(ROOT))
from scripts.discovery.common import decode, digest, require
from scripts.discovery.domain import Domain
from scripts.discovery.present import review_text


def open_domain(task, study):
    path = WORK / study / "sessions" / task / "journal.sqlite3"
    require(path.is_file(), "no_session")
    return Domain(path)


def show(dm):
    state = dm.inspect()
    for source in state["sources"]:
        print(source["id"], source["title"], source["text"])
    for q in state["questions"]:
        print(q["id"], q["question"], q.get("witness", q.get("missing")))
    if state.get("pending"):
        print(review_text(dm.review(), state))


def adopt(task, study, spec):
    dm = open_domain(task, study)
    path = WORK / "approved" / (task + ".json")
    require(not path.exists(), "already_sealed")
    info = dm.review()
    require(info["current"] and info["report"]["passed"], "failed_checks")
    version = info["version"]
    require(spec["version"] == version and spec["token"] == info["token"], "not_reviewed")
    for case in spec["examples"]:
        output = dm.verify_example(version, dm.review()["token"], case["input"], case["expected"])
        require(output["matched"], "independent_mismatch", output["id"])
    dm.adopt(version, dm.review()["token"])
    state = dm.inspect()
    write_once(path, {"round": study, "sources": state["sources"], "active_sha256": digest(state["active"]),
                      "examples": spec["examples"], "head": dm.history()["head"]})
    print("approved for synthetic use", task, digest(state["active"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("study", choices=("initial", "revised", "followup", "strict", "staged", "refined", "assisted"))
    parser.add_argument("task", choices=tuple("abcdefghij"))
    parser.add_argument("--adopt", action="store_true")
    args = parser.parse_args()
    if args.adopt:
        adopt(args.task, args.study, decode(sys.stdin.buffer.read()))
    else:
        show(open_domain(args.task, args.study))
