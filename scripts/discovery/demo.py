"""Reproduce the synthetic development trial without a provider or a persistent workspace."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .common import decode, require
from .domain import Domain
from .materials import ROOT, read_material
from .mcp import call
from .learner import parse_action
from .present import summary

EXAMPLES = ROOT / "examples/discovery"


def story(name="folio"):
    return decode((EXAMPLES / (name + ".json")).read_bytes())


def install(domain, example):
    for material in example["materials"]:
        _, body = read_material(EXAMPLES / material["file"])
        domain.source(material["title"], body)


def synthetic_check(domain, example):
    """An additional disclosed development example, never part of the learner prompt."""
    review = domain.review()
    checks = decode((EXAMPLES / "operator.json").read_bytes())
    spec = checks[example["materials"][0]["file"]][review["version"]]
    result = domain.verify_example(review["version"], review["token"], spec["input"], spec["expected"])
    require(result["matched"], "demo_example_failed", result["id"])


def response(reply):
    raw = json.dumps(reply["action"], ensure_ascii=False, separators=(",", ":"))
    if reply.get("fenced"):
        raw = "\x60\x60\x60json\n" + raw + "\n\x60\x60\x60"
    return raw


def replay(domain, example, show=lambda message: None, observe=None):
    """Reproduce only the named, already released examples. Never used for live inference."""
    install(domain, example)
    results = []
    for index, turn in enumerate(example["turns"]):
        request = turn["request"]
        show("\n利用者　" + request)
        if index or turn.get("saved"):
            domain.source("対話", request, "user")
        retry = None
        for position, reply in enumerate(turn["replies"]):
            require(not position or retry is not None, "unexpected_retry")
            raw = response(reply)
            if observe:
                observe(reply["attempt"], domain.inspect(), request, retry, raw)
            act = parse_action(raw)
            output = call(domain, act["action"], act["arguments"])["structuredContent"]
            show(summary(act["action"], output))
            checks = output.get("checks", {})
            failure = output if "error" in output else checks if checks.get("passed") is False else None
            retry = {"previous": act, "report": failure} if failure else None
        require(not retry, "unresolved_failure")
        results.append(output)
        if turn.get("reviewed"):
            require(act["action"] == "propose_model" and output["status"] == "candidate", "demo_not_checked")
            synthetic_check(domain, example)
            review = domain.review(output["id"])
            domain.adopt(review["version"], review["token"])
            show("【合成デモの確認操作を再生】 " + review["version"] + " を一時領域で採用")
    return results


def demonstrate():
    print("合成業務の再生試験です。保存済みの LLM 応答を使い、検査と試算を実行します。")
    with TemporaryDirectory() as temp:
        path = Path(temp) / "journal.sqlite3"
        domain = Domain(path)
        results = replay(domain, story(), print)
        previous = next(r for r in results if "output" in r)
        reopened = Domain(path)
        version = reopened.inspect()["active"]["id"]
        current = reopened.run_case(version=version, inputs=previous["inputs"],
                                    source=previous["source"],
                                    origins=[{"field": o["field"], "quote": o["quote"]}
                                             for o in previous["origins"]])
        print("\n再起動して同じ案件を再計算")
        print(summary("run_case", current))
        print(f"保存された旧結果 {previous['output']['result']} → 更新後 {current['output']['result']}")
