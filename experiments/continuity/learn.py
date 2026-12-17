"""Blind formation stage. Only the material and, on request, the reply may be opened."""
import argparse
import sys

from offline import Local, ROOT, WORK, checksum, read, write_once

sys.path.insert(0, str(ROOT))
from scripts.discovery.common import digest, require
from scripts.discovery import bridge
from scripts.discovery.learner import full_prompt
from scripts.discovery.host import Host

TASKS = tuple("abcdefghij")


def disclosed(task, section):
    require(task in TASKS and section in ("material", "answer"), "closed_section")
    folder = WORK / "papers" / task
    path = folder / (section + ".json")
    require(read(folder / "seal.json")[section] == checksum(path), "paper_changed")
    return read(path)


def send(ctx, local, message, save=False):
    start = len(local.stats)
    ctx.session.study(message, save=save)
    adapter = ctx.agent.llm
    value = adapter.outcome or {}
    action = (adapter.action or {}).get("action", "invalid")
    checks = value.get("checks", {})
    return {"action": action, "status": value.get("status", "submitted" if value else "no_record"),
            "calls": local.stats[start:], "error": value.get("error", checks.get("error")),
            "id": value.get("id")}


def form(local, folder, task):
    directory = folder / "sessions"
    paper = disclosed(task, "material")
    host = Host(directory, task, sys.executable, local)
    try:
        events = host.domain.history()["events"]
        if events:
            initial = host.domain.inspect()["sources"]
            require([e["id"] for e in events] == ["s1"] and len(initial) == 1 and
                    initial[0]["text"] == paper["manual"] and initial[0]["title"] == paper["title"],
                    "not_empty", task)
        ctx = host.create(lambda *_: False)
        if not events:
            host.domain.source(paper["title"], paper["manual"])
        steps = [send(ctx, local, paper["goal"] + "。この業務を学習してください。足りない点だけ確認してください。")]
        if steps[-1]["action"] == "ask_user" and steps[-1]["id"]:
            reply = disclosed(task, "answer")
            if reply:
                steps.append(send(ctx, local, reply, True))
        state = host.domain.inspect()
        pending = state.get("pending", {})
        data = {"steps": steps, "questions": len(state["questions"]),
                "proposals": [e["id"] for e in host.domain.history()["events"] if e["type"] == "proposal"],
                "candidate": pending.get("checked", False),
                "model_sha256": digest(pending["model"]) if pending.get("checked") else None,
                "head": host.domain.history()["head"]}
        write_once(folder / (task + ".json"), data)
        print(task, data, flush=True)
    finally:
        host.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("round", choices=("initial", "revised", "followup", "strict", "staged", "refined"))
    parser.add_argument("tasks", nargs="*", default=list(TASKS))
    args = parser.parse_args()
    if args.round == "initial":
        # Keep the original full guidance for reproducible pre-change trials.
        bridge.prompt = full_prompt
    local = Local(args.round)
    for task in args.tasks:
        require(task in TASKS, "invalid_task")
        folder = WORK / args.round
        if not (folder / (task + ".json")).exists():
            form(local, folder, task)


if __name__ == "__main__":
    main()
