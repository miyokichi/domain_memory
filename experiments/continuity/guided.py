"""Follow-up with operator-specified raw input columns and output type. No SQL or tests on stdin."""
import argparse
import sys

from learn import Host, Local, TASKS, WORK, send
from offline import write_once
from refined import samples
from stages import expression, lesson
from scripts.discovery.common import decode, digest, encode, obj, require
from scripts.discovery.engine import fields


def compose(local, request, form):
    material = lesson(request)
    state = request["state"]
    mode, columns = form["table"], form["fields"]
    require(mode in ("job", "items") and form["result_type"] in ("integer", "string"), "bad_layout")
    fields(columns, mode)
    correction = request.get("correction")
    if correction:
        previous = correction["previous"]
        model = previous["arguments"]["model"]
        model["sql"] = expression(local, material, mode, columns,
                                  {"previous_expression": model["sql"][7:].rsplit(" AS result", 1)[0],
                                   "report": correction["report"]})
        return encode(previous)
    refs = [{"source": s["id"], "quote": s["text"]} for s in state["sources"]]
    model = {"purpose": material["goal"], "scope": material["manual"],
             "inputs": columns if mode == "job" else [],
             "rules": [dict(id="r", claim=" ".join(ref["quote"] for ref in refs), citations=refs)]}
    if mode == "items":
        model["items"] = columns
    model["sql"] = expression(local, material, mode, columns)
    tests = samples(local, material, mode, columns, form["result_type"])
    answers = [dict(question=q["id"], **refs[-1]) for q in state["questions"]]
    return encode({"action": "propose_model", "arguments": dict(
        base="new", reason="確認済みの入力定義と業務資料から試算", model=model, tests=tests, answers=answers)})


class Guided(Local):
    def __init__(self, form):
        super().__init__("refined")
        self.form = obj(form, ("fields", "table", "result_type"))

    def complete(self, model, messages, tools):
        require(model == "replay" and not tools.names() and
                [m.role for m in messages] == ["system", "user"], "unexpected_host_request")
        value = compose(self, decode(messages[1].content), self.form)
        self.stats[-1]["action"] = "propose_model"
        return {"content": value, "tool_calls": []}


def run(task, data):
    directory = WORK / "assisted"
    local = Guided(data)
    host = Host(directory / "sessions", task, sys.executable, local)
    try:
        state = host.domain.inspect()
        require(state["sources"] and not state.get("pending") and not state["active"], "not_ready")
        ctx = host.create(lambda *_: False)
        steps = [send(ctx, local, "確認した入力定義で計算を提案してください")]
        pending = host.domain.inspect().get("pending", {})
        summary = {"steps": steps, "candidate": pending.get("checked", False),
                   "questions": len(state["questions"]), "fields_sha256": digest(data)}
        write_once(WORK / "guided" / (task + ".json"), summary)
        print(summary)
    finally:
        host.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=TASKS)
    args = parser.parse_args()
    run(args.task, decode(sys.stdin.buffer.read()))
