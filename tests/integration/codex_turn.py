"""One offline little_agent turn, with Codex choosing calls via JSON lines or files.

Use only a trusted project-generated stdio config and synthetic input files.
All four paths are explicit. The transcript is for development, never formal scoring.
"""
import argparse
from contextlib import closing, redirect_stdout
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import monotonic, sleep

from little_agent import agents
from little_agent.config import AgentConfig
from little_agent.control import StopController
from little_agent.factory import build_agent
from little_agent.mcp.manager import McpManager
from little_agent.session import ChatSession

PREFIX = "mcp__domain_model__"


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def publish(path, data):
    pending = path.with_suffix(".tmp")
    pending.write_text(encode(data) + "\n", encoding="utf-8")
    pending.rename(path)


class LocalTurn:
    def __init__(self, options, log, instructions):
        self.options = options
        self.log = log
        self.instructions = instructions
        self.started = monotonic()
        self.step = 0
        self.answer = None

    def record(self, kind, data):
        event = {"step": self.step, "elapsed_s": round(monotonic() - self.started, 3), kind: data}
        print(encode(event), file=self.log, flush=True)

    def exchange(self, request):
        self.record("request", request)
        if self.options.files:
            folder = self.options.run_dir
            publish(folder / f"request-{self.step}.json", request)
            reply = folder / f"reply-{self.step}.json"
            deadline = monotonic() + 600
            while not reply.is_file():
                if monotonic() >= deadline:
                    raise TimeoutError(reply.name)
                sleep(0.1)
            raw = reply.read_text(encoding="utf-8-sig")
        else:
            print(encode(request), file=sys.__stdout__, flush=True)
            raw = input()
        data = json.loads(raw)
        self.record("reply", data)
        return data

    def complete(self, model, messages, tools):
        self.step += 1
        names = {name for name in tools.names() if name.startswith(PREFIX)}
        if self.step == 1:
            specs = [s["function"] for s in tools.openai_schemas() if s["function"]["name"] in names]
            if not specs:
                raise ValueError("no domain_model tools")
            request = {"task": messages[-1].content, "instructions": self.instructions, "tools": specs}
        else:
            if messages[-1].role != "tool":
                raise ValueError("expected a tool result")
            request = {"tool_result": messages[-1].content}
        data = self.exchange(request)
        if isinstance(data, dict) and data.keys() == {"answer"}:
            if isinstance(data["answer"], str) and data["answer"].strip():
                self.answer = data["answer"].strip()
                return {"content": self.answer, "tool_calls": []}
        if (not isinstance(data, dict) or data.keys() != {"name", "arguments"}
                or data["name"] not in names or not isinstance(data["arguments"], dict)):
            raise ValueError("expected an answer or an available domain_model call")
        return {"content": "", "tool_calls": [{"id": f"call{self.step}", **data}]}


def run(options):
    prompt = options.prompt.read_text(encoding="utf-8-sig").strip()
    if not options.workspace.is_dir() or not prompt:
        raise ValueError("prepare a synthetic workspace and a nonempty task")
    config = AgentConfig(model="local", workspace=options.workspace.resolve(),
                         require_confirmation=True, max_tool_steps=12, max_delegation_depth=0,
                         openai_api_key=None, openai_base_url="https://example.invalid",
                         enable_logging=False, mcp_config_paths=(options.config.resolve(),))
    profile = replace(agents.default_profile(config), skill_dirs=(), core_tools=[])
    options.run_dir.mkdir(parents=True, exist_ok=False)
    path = options.run_dir / "transcript.jsonl"
    with closing(McpManager.from_config(config)) as manager, path.open("x", encoding="utf-8") as log:
        state = manager.states.get("domain_model")
        if state is None or not state.config.command or state.config.url:
            raise ValueError("expected a trusted domain_model stdio config")
        view = manager.view(["domain_model"])
        if not view.connected:
            raise ValueError(view.warnings())
        agent = build_agent(config, profile, lambda name, args: name.startswith(PREFIX),
                            StopController(config.stop_hotkey), mcp=view)
        bridge = LocalTurn(options, log, [text for _, text in view.sections()])
        agent.llm = bridge
        text = ChatSession(agent).send(prompt)
        if bridge.answer is None or text != bridge.answer:
            raise ValueError("incomplete turn")
        bridge.record("final", text)
    result = {"answer": text, "transcript_sha256": sha256(path.read_bytes()).hexdigest()}
    publish(options.run_dir / "final.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("config", "workspace", "prompt", "run-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--files", action="store_true", help="request-N.json / reply-N.json in new run directory")
    options = parser.parse_args()
    # The local server only needs executables, user directories and its Lean toolchain.
    for key in list(os.environ):
        if key.upper() not in {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "HOME",
                               "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "ELAN_HOME"}:
            del os.environ[key]
    with redirect_stdout(sys.stderr):
        result = run(options)
    print(encode(result), flush=True)
