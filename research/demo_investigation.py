"""3E.1 live paired runs. Only the archived, pinned single-destination transport is used."""
import importlib.util
import os
from pathlib import Path
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from investigation import Investigation, cases, finish
from replay_handoff import read
from review_response import OLD, OUT, checksum, save
from semantic_proposal import require
from semantic_transfer import canonical, digest
from source_agent import MeasurementTool
from source_meaning import definitions
from source_reader import BOOK, ROOT, SYNTHETIC, workbook

LITTLE = (ROOT.parent.parent if ROOT.name == "research" else ROOT.parent) / "little_agent"
MODEL = "qwen3.8-flash-next"


def settings():
    source = OLD/"e3-plan.json"
    require(checksum(source)=="80c7a7febffc34f0c7ca50837f53ea5eec3fbe78209d583329ba9db460a9691d",
            "wrong prompt source")
    prior = read(source)
    frozen = definitions()
    require(frozen.sha256==prior["definition_sha256"] and MODEL==prior["model"], "unexpected setup")
    system = (prior["prompt"] + canonical(frozen.payload()) +
              "\nsnapshotは合成試験の資料スナップショット番号で印字された資料版とは独立。"
              "ルートは現在、heldは所持する照合済み資料。現在の観測について簡潔に答える。")
    return dict(system=system, task=prior["task"], model=MODEL, temperature=0, max_steps=3,
                definition_sha256=frozen.sha256, workbook_sha256=SYNTHETIC,
                agent_sha256=prior["agent_sha256"], retries=0, prompt_sha256=digest([system,prior["task"]]))


def schema():
    return [dict(type="function",function=dict(name=MeasurementTool.name,
                description=MeasurementTool.description,parameters=MeasurementTool.parameters))]


class Tool(MeasurementTool):
    def __init__(self, state):
        self.state = state

    def run(self, context, **kwargs):
        from little_agent.tools.base import ToolResult
        try:
            require(context.path_policy.resolve(BOOK.name,access="read")==BOOK, "unexpected path")
            return ToolResult(True,canonical(self.state.request(kwargs)))
        except Exception as exc:
            return ToolResult(False, type(exc).__name__)


class Session:
    """Project only synthetic context and a verified same-trial tool result to the wire."""
    def __init__(self, state, ctx, config, ask):
        self.state, self.ctx, self.config, self.ask = state, ctx, config, ask
        self.messages = [dict(role="system",content=config["system"]),
                         dict(role="user",content=config["task"]+"\n"+canonical(ctx))]
        self.events, self.turns, self.attempts = [], [], []
        self.stop_reason = None

    def stop(self, reason):
        self.stop_reason = reason
        return dict(content="",tool_calls=[])

    def complete(self, model, messages, tools):
        from little_agent.agent import Agent
        from little_agent.llm import OpenAICompatibleChatClient
        require(model == MODEL and canonical(tools.openai_schemas())==canonical(schema()),
                "unexpected tool registry")
        require([m.role for m in messages]==["system","user"]+["assistant","tool"]*len(self.turns)
                and messages[1].content==Agent._compose_prompt(self.config["task"],self.ctx),
                "unexpected context")
        if self.turns:
            event = self.state.events[-1]
            if event["kind"] not in ("read","reuse"):
                return self.stop(event["kind"])
            call = self.attempts[-1]
            data = canonical(event["output"])
            require(messages[-1].tool_call_id==call["id"] and
                    messages[-1].content=="[read_measurement]\nOK: "+data, "invalid tool receipt")
            self.messages.extend([dict(role="assistant",content="",tool_calls=[dict(id=call["id"],
                type="function",function=dict(name=MeasurementTool.name,arguments=canonical(call["arguments"])))]),
                dict(role="tool",tool_call_id=call["id"],content=data)])
        response = self.ask(self.messages,self.events,tools=schema(),tool_choice="auto")
        self.turns.append(response)
        calls = OpenAICompatibleChatClient._tool_calls(response)
        self.attempts.extend(calls)
        if len(calls)>1 or any(c["name"]!=MeasurementTool.name for c in calls):
            return self.stop("unsupported_request")
        if calls and self.events[-1]["finish"]!="tool_calls":
            return self.stop("invalid_tool_finish")
        if not calls and self.events[-1]["finish"]!="stop":
            return self.stop("incomplete_response")
        return dict(content=response.get("content") or "",tool_calls=calls)


def trial(ctx, prior, controlled, config, excel, ask):
    from little_agent.agent import Agent
    from little_agent.config import AgentConfig
    from little_agent.control import StopController
    from little_agent.skills.loader import SkillLoader
    from little_agent.tools.base import ToolRegistry
    from little_agent.memory.store import NullMemoryStore

    class OfflineStop(StopController):
        def arm(self):
            pass

    start = time.perf_counter()
    state = Investigation(ctx,prior,controlled,excel)
    session = Session(state,ctx,config,ask)
    tools = ToolRegistry()
    tools.register(Tool(state))
    cfg = AgentConfig(model=MODEL,workspace=BOOK.parent,openai_api_key=None,openai_base_url="",
                      require_confirmation=True,enable_auto_learning=False,max_delegation_depth=0,
                      enable_work_review=False,enable_logging=False,max_tool_steps=config["max_steps"])
    agent = Agent(cfg, SkillLoader([]), tools=tools, llm=session, memory=NullMemoryStore(),
                  stop=OfflineStop(""),confirm=lambda *_:False)
    trace, body, error = [], None, None
    try:
        reply = agent.run(config["task"],context=ctx,history=[],capture_work_trace=True)
        trace = reply.work_trace
        last = session.turns[-1] if session.turns else {}
        error = session.stop_reason
        if not error and (not session.events or "error" in session.events[-1]):
            error = "transport_failure"
        if not error and last.get("tool_calls"):
            error = "no_final_answer"
        if not error:
            body = last.get("content")
            if body and body.strip():
                require(body.strip()==reply.text.strip(), "final message mismatch")
    except Exception as exc:
        error = type(exc).__name__
    result = finish(state.evidence, body, error)
    return dict(initial=ctx, events=session.events, turns=session.turns, attempts=session.attempts,
                actions=state.events, trace=trace, body=body, error=error, final=result,
                reads=state.reads, evidence=state.evidence, seconds=round(time.perf_counter()-start,4))


def module(path, name):
    spec = importlib.util.spec_from_file_location(name,path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def identity():
    s = BOOK.stat()
    return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)


def run():
    config = settings()
    require(checksum(OLD/"live.py")=="f832e17219586e2611a367ad650ebd41bc64da91305080567e4dac06ad7f8faf"
            and checksum(LITTLE/"little_agent/agent.py")==config["agent_sha256"], "runtime changed")
    require(not any((BOOK.parent/name).exists() for name in ("AGENTS.md","agent.md")), "workspace profile")
    ask = module(OLD/"live.py","approved_live").ask
    excel = module(LITTLE/"little_agent/builtin_skills/excel-file/scripts/excel_file.py","excel_file")
    stamp = identity()
    workbook()
    plan = list(cases())
    folder = OUT/"r3"
    folder.mkdir(parents=True, exist_ok=False)
    files = {"plan.json":save(folder/"plan.json",config)}
    for arm in ("agent","controlled"):
        for test, ctx, prior in plan:
            require(identity()==stamp,"workbook changed")
            record = trial(ctx, prior, arm=="controlled", config, excel, ask)
            require(identity()==stamp,"workbook changed")
            name = arm+"-"+test["trial"]+".json"
            files[name] = save(folder/name,record)
            print(name,len(record["events"]),record["reads"],record["final"]["origin"],
                  record["seconds"],flush=True)
            require(all(e.get("served_model",MODEL)==MODEL for e in record["events"]), "model mismatch")
    workbook()
    save(folder/"manifest.json",dict(files=files,workbook_sha256=SYNTHETIC,full_integrity_reads=2))


if __name__=="__main__":
    for key in list(os.environ):
        if key.upper() not in {"SYSTEMROOT","PATH","WINDIR"}:
            del os.environ[key]
    tmp = OUT/"temp"
    tmp.mkdir(parents=True,exist_ok=True)
    for key in ("TEMP","TMP","TMPDIR","USERPROFILE","HOME"):
        os.environ[key] = str(tmp)
    os.chdir(tmp)
    sys.path.insert(1,str(LITTLE))
    run()
