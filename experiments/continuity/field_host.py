"""Use the real Little Agent command registry, fresh offline Qwen processes and stdio MCP."""
import argparse
import sys

from offline import Local, ROOT, WORK, checksum, read, write_once

sys.path.insert(0, str(ROOT))
from scripts.discovery.common import decode, digest, encode, require
from scripts.discovery.composition import CASES, FORMULA, OUTLINE, REPAIR
from scripts.discovery.host import Host
from scripts.discovery.mcp import record

LAB = WORK / "new"


def sealed(key, section):
    folder = LAB / key
    require(section in ("material", "answer"), "no_transfer")
    path = folder / f"{section}.json"
    require(checksum(path) == read(folder / "seal.json")[section], "source_changed")
    return read(path)


class Clerk(Local):
    def __init__(self, typed=False):
        super().__init__("refined")
        self.typed = typed

    def complete(self, model, messages, tools):
        require(model == "replay" and not tools.names() and [m.role for m in messages] == ["system", "user"],
                "unexpected_host_request")
        system = messages[0].content
        stage = "examples" if system.startswith(CASES) else {OUTLINE: "outline", FORMULA: "formula",
                                                            REPAIR: "repair"}[system]
        task = messages[1].content
        schema = None
        if self.typed and stage == "examples":
            data = decode(task)
            text = {"type": "string"}
            fields = {}
            for f in data["fields"]:
                value = {"type": "string" if f["type"] == "text" else f["type"]}
                if "choices" in f:
                    value["enum"] = f["choices"]
                fields[f["name"]] = value
            sample = record(fields)
            if data["table"] == "items":
                sample = record({"items": dict(type="array", items=sample, minItems=2, maxItems=3)})
            output = text if data["result"] == "text" else {"type": data["result"]}
            example = record({"input": sample, "calculation": text, "result": output})
            schema = record({"examples": dict(type="array", items=example, minItems=3, maxItems=3)})
        raw = self.generate(messages[0].content, task, limit=780, schema=schema)
        self.stats[-1].update(stage=stage, input_sha256=digest(task))
        return {"content": raw, "tool_calls": []}


def step(key, action, plan=None):
    folder = LAB / key
    require(not (folder / (action + ".json")).exists(), "already_done")
    local = Clerk(typed=action == "typed")
    host = Host(LAB / "db", key, sys.executable, local)
    try:
        ctx = host.create(lambda *_: False)

        def command(body):
            return ctx.registry.dispatch(ctx, body).output

        dm = host.domain
        paper = sealed(key, "material")
        outcome = {}
        if action == "draft":
            require(not dm.inspect()["sources"], "already_started")
            dm.source(paper["title"], paper["manual"])
            line = command("/outline " + paper["goal"])
            if ctx.session.outline:
                outcome["plan"] = ctx.session.outline[0]
        elif action == "reply":
            previous = read(folder / "draft.json")
            require("資料の確認箇所" in previous["message"], "no_notice")
            answer = sealed(key, "answer")
            require(answer, "no_answer")
            command("/note " + answer)
            line = command("/outline " + paper["goal"])
            if ctx.session.outline:
                outcome["plan"] = ctx.session.outline[0]
        elif action in ("compose", "recheck", "corrected", "typed"):
            chosen = "reply" if (folder / "reply.json").exists() else "draft"
            previous = read(folder / f"{chosen}.json")
            if action in ("recheck", "corrected", "typed"):
                prior = read(folder / "compose.json")
                require("calcation" in prior["message"], "no_format_error")
                plan = prior["plan"]
            data = plan or previous["plan"]
            if action == "corrected" and key == "k":
                require(dm.review()["version"] == "p3", "unexpected_revision")
                line = command("/repair p3 最後に予備として必ず1箱を足します。")
            else:
                line = command("/compose " + encode(data))
            outcome.update(plan=data, assisted=data != previous.get("plan"))
            if action == "recheck":
                require([s["input_sha256"] for s in prior["usage"]] == [s["input_sha256"] for s in local.stats],
                        "different_request")
            pending = dm.inspect().get("pending")
            if pending:
                proposal = dm.review()
                outcome.update(arguments=proposal["arguments"], report=proposal["report"])
                outcome["report"].pop("tests", None)
        record = dict(message=line, usage=local.stats, **outcome)
        write_once(folder / f"{action}.json", record)
        print(key, line[:680], flush=True)
    finally:
        host.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["draft", "reply", "compose", "recheck", "corrected", "typed"])
    parser.add_argument("keys", nargs="+", choices=tuple("klmn"))
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    for key in args.keys:
        step(key, args.action, decode(sys.stdin.buffer.read()) if args.plan else None)
