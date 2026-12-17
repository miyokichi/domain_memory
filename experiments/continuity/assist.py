"""An assisted synthetic turn through the installed host and a fresh stdio server.

The operator supplies one action on stdin. No provider, table, prior trial or answer key is loaded.
A supervisor statement may be opened only after the question is stored.
"""
import argparse
import sys

from learn import TASKS, disclosed
from local_review import show
from offline import WORK
from scripts.discovery.common import decode, encode, require
from scripts.discovery.host import Host


class OneAction:
    def __init__(self, action):
        self.action = action

    def complete(self, model, messages, tools):
        require(model == "replay" and not tools.names(), "unexpected_host_request")
        if self.action is None:
            raise RuntimeError("no_automatic_resubmission")
        raw = encode(self.action)
        self.action = None
        return {"content": raw, "tool_calls": []}


def submit(key, action):
    paper = disclosed(key, "material")
    require(action["action"] in ("ask_user", "propose_model"), "invalid_action")
    host = Host(WORK / "assisted" / "sessions", key, sys.executable, OneAction(action))
    try:
        domain = host.domain
        if not domain.inspect()["sources"]:
            domain.source(paper["title"], paper["manual"])
        ctx = host.create(lambda *_: False)
        before = domain.history()["head"]
        ctx.session.study(paper["goal"])
        require(before != domain.history()["head"], "action_rejected")
        if action["action"] == "ask_user":
            require(domain.history()["events"][-1]["type"] == "question", "not_asked")
            answer = disclosed(key, "answer")
            if answer:
                domain.source("対話", answer, "user")
        show(domain)
    finally:
        host.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=TASKS)
    args = parser.parse_args()
    submit(args.task, decode(sys.stdin.buffer.read()))
