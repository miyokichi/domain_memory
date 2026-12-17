"""Last synthetic trial, through ChatSession + the stdio subprocess. Dry-run by default."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.discovery.common import encode, require
from scripts.discovery.host import Host
from scripts.discovery.learner import prompt
from scripts.discovery.materials import read_material, receive

DOCUMENT = ROOT / "examples/discovery/proof-1.md"
REQUEST = "初めて担当する業務です。資料を読んで、次から図案ごとに履歴を渡せば次工程を答えられるようにしてください。"
NAME = "proof_live"


def fixture():
    title, text = read_material(DOCUMENT)
    sources = [{"id": "s1", "kind": "document", "title": title, "text": text},
               {"id": "s2", "kind": "user", "title": "対話", "text": REQUEST}]
    return {"synthetic": True, "state": {"sources": sources, "active": None, "questions": [], "issues": []},
            "request": REQUEST}


class OneCall:
    """Check the exact bytes to be sent and stop the normal repair path at the provider boundary."""
    def __init__(self, client, model, approved):
        self.client = client
        self.model = model
        self.approved = approved
        self.sent = 0
        self.attempts = 0
        self.response = None

    def complete(self, model, messages, tools):
        self.attempts += 1
        if self.sent:
            raise RuntimeError("No second call")
        require(not tools.names() and [(m.role, m.content) for m in messages] == self.approved,
                "unexpected_input")
        self.sent += 1
        if self.client is None:
            self.response = {"content": '{"action":"unknown","arguments":{}}'}
        else:
            self.response = self.client.complete(self.model, messages, tools)
        return self.response


def live(client, model, messages, body):
    require(body == fixture(), "synthetic_input_changed")
    provider = OneCall(client, model, [(m.role, m.content) for m in messages])
    with TemporaryDirectory() as tmp:
        host = Host(tmp, "synthetic", sys.executable, provider)
        try:
            context = host.create(lambda *_: False)
            receive(host.domain, [DOCUMENT])
            context.session.send(REQUEST)
            require(provider.sent == 1 and provider.response, "incomplete_session")
            result = context.agent.llm.outcome or {}
            require(not host.domain.inspect()["active"], "unexpected_adoption")
            print(encode({"calls": provider.sent, "attempted": provider.attempts,
                          "mcp": result.get("status"), "checks": result.get("checks", {}).get("passed"),
                          "adopted": False}))
            if client is None:
                require(provider.attempts == 2, "retry_guard_not_exercised")
            return provider.response
        finally:
            host.close()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        from little_agent.messages import Message
        body = fixture()
        system, task = prompt(body["state"], body["request"])
        live(None, "offline", [Message(role="system", content=system), Message(role="user", content=task)], body)
    else:
        from experiments.discovery import trial_call
        require(len(sys.argv) == 3 and sys.argv[1] == NAME, "wrong_live_task")
        sys.exit(trial_call.main(NAME, sys.argv[2], through_session=live))
