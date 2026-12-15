"""One disposable suggestion. Only the two built-in notes can go on the wire."""
import hashlib
import http.client
import json
from pathlib import Path
import sys
import time

HOST, PORT = "192.168.11.12", 8080
MODEL = "qwen3.8-flash-next"
NOTES = {"X":"対象Viaの上部で測定した平均値。","Y":"対象Viaの底部で測定した平均値。"}
TASK = ("合成帳票です。底部を表す注記候補を一つ挙げ、記号をmark、原文をquoteとする"
        "JSONオブジェクトだけを返してください。合否と数値は出力しないでください。\n"
        + "\n".join(f"{key} {note}" for key,note in NOTES.items()))


def payload():
    return json.dumps(dict(model=MODEL,temperature=0,stream=False,max_tokens=1024,
                           messages=[dict(role="user",content=TASK)]),
                      ensure_ascii=False,separators=(",",":")).encode()


def require(ok):
    if not ok:
        raise ValueError("advisor contract")


def query():
    # Direct literal IP, no proxy, credentials, discovery, redirect handler or retries.
    connection = http.client.HTTPConnection(HOST,PORT,timeout=115)
    try:
        connection.request("POST","/v1/chat/completions",payload(),{"Content-Type":"application/json"})
        response = connection.getresponse()
        require(response.status==200)
        raw = response.read(262145)
        require(len(raw)<=262144)
        answer = json.loads(raw)
        require(answer["model"]==MODEL)
        choice, = answer["choices"]
        msg = choice["message"]
        require(choice["finish_reason"]=="stop" and not msg.get("tool_calls") and not msg.get("function_call"))
        return msg["content"]
    finally:
        connection.close()


class Client:
    def __init__(self,model):
        self.model = model
        self.calls = 0
        self.requests = 0

    def suggest(self):
        require(self.calls==0 and self.model in ("mock",MODEL))
        self.calls += 1
        if self.model=="mock":
            return json.dumps(dict(mark="Y",quote=NOTES["Y"]),ensure_ascii=False)
        self.requests += 1
        return query()

    def complete(self,model,messages,tools):
        require(model==self.model and not tools.names())
        require([m.role for m in messages]==["system","user"] and messages[-1].content==TASK)
        # Never forward the runtime's system prompt, paths or history.
        return dict(content=self.suggest(),tool_calls=[])


def via_agent(client):
    root = Path(__file__).resolve().parent
    sibling = (root.parent.parent if root.name == "research" else root.parent) / "little_agent"
    packages = sibling/".venv"/"Lib"/"site-packages"
    if not packages.is_dir():
        packages = sibling/".venv"/"lib"/f"python{sys.version_info.major}.{sys.version_info.minor}"/"site-packages"
    require(packages.is_dir() and (sibling/"little_agent"/"agent.py").is_file())
    # -S skips site initialization, editable install hooks and .pth files.
    sys.path.extend([str(sibling),str(packages)])
    from little_agent.agent import Agent
    from little_agent.config import AgentConfig
    from little_agent.control import StopController
    from little_agent.memory.store import NullMemoryStore
    from little_agent.skills.loader import SkillLoader
    from little_agent.tools.base import ToolRegistry

    class Headless(StopController):
        def arm(self):
            # No desktop or input devices in this single-turn read-only job.
            pass

    workspace = Path.cwd()
    profile = AgentConfig(model=client.model,workspace=workspace,require_confirmation=True,
                          openai_api_key=None,openai_base_url="",enable_auto_learning=False,
                          enable_work_review=False,enable_logging=False,max_delegation_depth=0,
                          max_tool_steps=1,mcp_config_paths=(),agents_dir=workspace/"agents",
                          skill_library_dir=workspace/"skills",llm_timeout_seconds=115)
    engine = Agent(profile,SkillLoader([]),tools=ToolRegistry(),core_tools=set(),
                   memory=NullMemoryStore(),llm=client,confirm=lambda *_:False,stop=Headless(""))
    return engine.run(TASK,history=[]).text


def candidate(text):
    def unique(items):
        require(len(items)==len(dict(items)))
        return dict(items)
    text = text.strip()
    if text.startswith("```json\n") and text.endswith("\n```"):
        text = text[len("```json\n"):-len("\n```")]
    obj = json.loads(text,object_pairs_hook=unique)
    require(type(obj) is dict and set(obj)=={"mark","quote"} and
            obj["mark"] in NOTES and obj["quote"]==NOTES[obj["mark"]])
    return obj


def worker(model,runtime):
    require(model in ("mock",MODEL) and runtime in ("direct","little-agent"))
    start = time.monotonic()
    client = Client(model)
    record = dict(model=model,runtime=runtime,agent_ran=False,status="failed")
    connections = 0
    def guard(event,args):
        nonlocal connections
        if event=="socket.connect":
            require(client.requests==1 and connections==0 and args[1]==(HOST,PORT))
            connections += 1
        if event=="socket.getaddrinfo":
            require(client.requests==1 and args[:2]==(HOST,PORT))
        if event.startswith(("socket.sendto","socket.bind","subprocess.","os.system","sqlite3.connect")):
            raise PermissionError("unexpected operation")
    sys.addaudithook(guard)
    try:
        if runtime=="little-agent":
            reply = via_agent(client)
            record["agent_ran"] = True
        else:
            reply = client.suggest()
        record["reply_sha256"] = hashlib.sha256(reply.encode()).hexdigest()
        record["format"] = "json_fence" if reply.strip().startswith("```json\n") else "plain"
        record.update(candidate=candidate(reply),status="candidate")
    except Exception as exc:
        record.update(error=type(exc).__name__,errno=getattr(exc,"errno",None))
    record.update(requests=client.requests,connections=connections,seconds=round(time.monotonic()-start,3))
    if client.requests:
        record["payload_sha256"] = hashlib.sha256(payload()).hexdigest()
    return record


if __name__=="__main__":
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    print(json.dumps(worker(*sys.argv[1:]),ensure_ascii=True))
