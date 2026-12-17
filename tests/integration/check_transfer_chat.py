"""Reproduce all three studies and new forms via real Little Agent + stdio. No LLM requests."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiments.discovery.inputs import REQUESTS, task
from experiments.discovery.reproduce import confirm_recorded
from experiments.discovery.score import frozen
from scripts.discovery.common import decode, require
from scripts.discovery.demo import EXAMPLES, install, response, story, synthetic_check
from scripts.discovery.host import Host


class Playback:
    def __init__(self):
        self.queue = []
        self.task = None

    def complete(self, model, messages, tools):
        require(model == "replay" and not tools.names() and self.queue, "unexpected_model_request")
        require([m.role for m in messages] == ["system", "user"], "unexpected_context")
        self.task = decode(messages[1].content)
        return {"content": self.queue.pop(0)}


def command(context, text):
    dispatched = context.registry.dispatch(context, text)
    require(dispatched is not None and dispatched.agent_prompt is None, "not_local", text)
    return dispatched.output


def check(directory, name, record):
    provider = Playback()
    host = Host(directory, name, sys.executable, provider)
    try:
        ctx = host.create(lambda *_: False)
        example = story(name)
        install(host.domain, example)
        for turn in example["turns"]:
            provider.queue = [response(reply) for reply in turn["replies"]]
            ctx.session.study(turn["request"], save=turn is not example["turns"][0])
            require(not provider.queue, "recorded_repair_missing", name)
            if turn.get("reviewed"):
                synthetic_check(host.domain, example)
                result = command(ctx, "/review")
                require(result.splitlines()[-1].startswith("/adopt "), "failed_review", result[:200])
                require("手元の試算に採用" in command(ctx, result.splitlines()[-1]), "failed_adoption")
    finally:
        host.close()
    host = Host(directory, name, sys.executable, provider)
    try:
        ctx = host.create(lambda *_: False)
        path = EXAMPLES / "incoming" / f"{name}.csv"
        require("資料を登録" in command(ctx, f'/source "{path}"'), "intake_failed")
        provider.queue.append(record["raw"])
        reply = ctx.session.study(REQUESTS[name])
        require("列の対応" in reply and not provider.queue, "table_not_run", reply[:200])
        require(provider.task["state"] == task(name, "m")["state"], "prompt_state_changed", name)
        output = confirm_recorded(host.domain, name, ctx.agent.llm.outcome)
        predicted = frozen()[name + "_m"]
        require(len(output["runs"]) == len(predicted), "missing_cases")
        for actual, saved in zip(output["runs"], predicted, strict=True):
            require({**actual["output"], "key": actual["key"], "rows": actual["rows"],
                     "status": actual["status"]} == {k: v for k, v in saved.items() if k != "sources"},
                    "prediction_changed", actual["id"])
        print(name, len(predicted), "件　再起動後の表の試算と固定済みの結果が一致")
    finally:
        host.close()


def main():
    trials = decode((ROOT / "experiments/discovery/trials.json").read_bytes())
    with TemporaryDirectory() as tmp:
        for name in REQUESTS:
            check(tmp, name, next(t for t in trials if t["name"] == name + "_m"))


if __name__ == "__main__":
    main()
