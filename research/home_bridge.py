"""A one-inference read-only little_agent tool. Never forward the raw conversation."""
import base64
import hashlib
import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parent
if __name__=="__main__":
    sys.path.insert(0,str(ROOT))
from home_advisor import HOST,PORT,MODEL
from home_store import CATALOG,inspect,question
from case_sources_4d import observe,interpret
from phase4_io import FLAGS,canonical,parse,digest,check,reduced_env
from replay_policy import question_actions,remap
from semantic_transfer import Frozen

BINDINGS=dict(version="home-1",definitions=[dict(temporary_id="position",proposed_name="位置"),
                                          dict(temporary_id="quote",proposed_name="引用")])
VOCAB=Frozen("home-1",digest(BINDINGS),canonical(BINDINGS).decode())


def check_note(text,raw):
    obj,_=remap(text,VOCAB,"")
    status,position,_=interpret(raw)
    check(status=="ok" and obj["quote"]==raw and obj["position"]==position,"unsupported quote or ID")
    return obj


def authorize(name,args,ids):
    check(name=="inspect_cases" and args=={"ids":ids} and len(set(ids))==len(ids)
          and 1<=len(ids)<=2 and set(ids)<=CATALOG.keys(),"unauthorized tool request")


def prompt(ids):
    check(1<=len(ids)<=2 and all(x in CATALOG for x in ids),"synthetic IDs only")
    return ("合成案件"+"と".join(ids)+"の原資料と規定を調べて、寸法判定の根拠と保留理由を教えてください。"
            "必要な資料は一覧順にまとめて取得してください。推測による回答は禁止です。")


def packet(ids):
    return dict(model=MODEL,temperature=0,max_tokens=1024,stream=False,
                messages=[dict(role="user",content=prompt(ids))],
                tools=[dict(type="function",function=dict(name=Inspection.name,
                      description=Inspection.description,parameters=Inspection.parameters))],tool_choice="auto")


def remote(ids,trace):
    body=canonical(packet(ids))
    trace.update(requests=1,request_sha256=hashlib.sha256(body).hexdigest())
    conn=http.client.HTTPConnection(HOST,PORT,timeout=115)
    try:
        conn.request("POST","/v1/chat/completions",body,{"Content-Type":"application/json"})
        response=conn.getresponse()
        trace["http"]=response.status
        check(response.status==200,"server response")
        data=response.read(262145)
        check(len(data)<=262144,"oversized")
        trace["response_sha256"]=hashlib.sha256(data).hexdigest()
        raw=parse(data)
        check(raw["model"]==MODEL,"model identity")
        choice,=raw["choices"]
        check(choice["finish_reason"] in ("stop","tool_calls"),"unfinished response")
        call,=choice["message"]["tool_calls"]
        check(call["type"]=="function","unexpected protocol")
        fn=call["function"]
        return fn["name"],parse(fn["arguments"])
    finally:
        conn.close()


class Inspection:
    name="inspect_cases"
    description="合成案件の原資料、承認済み使用条件、根拠付き判定と保留理由を取得する読み取り専用ツール。"
    requires_confirmation=False
    parameters=dict(type="object",properties=dict(ids=dict(type="array",items=dict(type="string"))),
                    required=["ids"],additionalProperties=False)

    def __init__(self,job,trace):
        self.job,self.trace=job,trace
        self.result=None

    def run(self,context,**params):
        from little_agent.tools.base import ToolResult
        authorize(self.name,params,self.job["ids"])
        check(not self.trace["tool_calls"],"repeated inquiry")
        call=dict(name=self.name,arguments=params)
        self.trace["tool_calls"].append(call)
        output={}
        for cid in params["ids"]:
            data=base64.b64decode(self.job["books"][cid],validate=True)
            book=observe(data)
            check(book["case_id"]==cid and book["source_id"]=="SYN-"+cid and
                  book["lot_id"]==CATALOG[cid][1],"identity mismatch")
            row=inspect(book,self.job["state"])
            quotes=[]
            for m in book["measurements"]:
                if m["status"]=="ok":
                    for n in m["notes"]:
                        attrs=check_note(json.dumps(dict(position=m["position"],quote=n["quote"])),n["raw"])
                        quotes.append(dict(cell=m["cell"],note=n["cell"],**attrs))
            gap=question(row)
            ask=question_actions([dict(observation=cid,gap=gap,decision=row["scope"],owner="human",
                                       changes=True,known=not gap,outside=False)])[0]
            output[cid]=dict(decision_sha256=digest(row),source_sha256=book["source_sha256"],
                             quote_evidence=quotes,rule_refs=row["rule_refs"],numeric=row["numeric"],
                             selected=row["selected_cell"],measurement_nm=row["measurement_nm"],
                             limit_nm=row["limit_nm"],hold_reason=row["hold_reason"],
                             question=gap if not ask["suppress"] else None)
        self.result=output
        call.update(output=output,output_sha256=digest(output))
        return ToolResult(True,canonical(output).decode())


def agent(job,trace):
    sibling = (ROOT.parent.parent if ROOT.name == "research" else ROOT.parent) / "little_agent"
    packages=sibling/".venv"/"Lib"/"site-packages"
    if not packages.is_dir():
        packages=sibling/".venv"/"lib"/f"python{sys.version_info.major}.{sys.version_info.minor}"/"site-packages"
    check(packages.is_dir() and (sibling/"little_agent/agent.py").is_file(),"little_agent unavailable")
    sys.path.extend([str(sibling),str(packages)])
    from little_agent.agent import Agent
    from little_agent.config import AgentConfig
    from little_agent.control import StopController
    from little_agent.memory.store import NullMemoryStore
    from little_agent.skills.loader import SkillLoader
    from little_agent.tools.base import ToolRegistry
    ids=job["ids"]
    tool=Inspection(job,trace)
    registry=ToolRegistry()
    registry.register(tool)

    class Headless(StopController):
        def arm(self):
            pass

    class OneTurn:
        def complete(self,model,messages,tools):
            trace["agent_turns"]+=1
            check(tools.names()==[tool.name] and model==job["model"],"unexpected capability")
            if trace["agent_turns"]==1:
                check([m.role for m in messages]==["system","user"] and messages[-1].content==prompt(ids),
                      "unexpected context")
                name,args=(tool.name,dict(ids=ids)) if model=="mock" else remote(ids,trace)
                authorize(name,args,ids)
                trace["proposal"]=dict(name=name,arguments=args,origin=model)
                return dict(content="",tool_calls=[dict(id="lookup",name=name,arguments=args)])
            check(trace["agent_turns"]==2 and tool.result and messages[-1].role=="tool"
                  and canonical(tool.result).decode() in messages[-1].content,"incomplete tool result")
            return dict(content=canonical(tool.result).decode(),tool_calls=[])

    cfg=AgentConfig(model=job["model"],workspace=Path.cwd(),require_confirmation=True,
                    openai_api_key=None,openai_base_url="",enable_auto_learning=False,
                    enable_work_review=False,enable_logging=False,max_delegation_depth=0,
                    max_tool_steps=2,mcp_config_paths=(),skill_library_dir=Path.cwd()/"skills")
    runtime=Agent(cfg,SkillLoader([]),tools=registry,core_tools=set(),memory=NullMemoryStore(),
                  llm=OneTurn(),confirm=lambda *_:False,stop=Headless(""))
    answer=runtime.run(prompt(ids),history=[])
    check(parse(answer.text)==tool.result and tool.result,"reply mismatch")
    trace.update(status="ok",final_answer=tool.result,final_origin="deterministic_tool",
                 second_turn="harness",agent_ran=True)


def worker(job):
    trace=dict(FLAGS,model=job["model"],requests=0,agent_turns=0,tool_calls=[],status="failed")
    started=time.monotonic()
    connections=0
    def guard(event,args):
        nonlocal connections
        if event=="socket.connect":
            check(trace["requests"]==1 and connections==0 and args[1]==(HOST,PORT),"destination")
            connections+=1
        if event=="socket.getaddrinfo":
            check(trace["requests"]==1 and args[:2]==(HOST,PORT),"destination")
        if event.startswith(("socket.sendto","socket.bind","subprocess.","os.system","sqlite3.connect")):
            raise PermissionError("forbidden capability")
    sys.addaudithook(guard)
    try:
        check(job["model"] in ("mock",MODEL),"model")
        agent(job,trace)
    except Exception as e:
        trace["error"]=type(e).__name__
    trace.update(seconds=round(time.monotonic()-started,4),connections=connections)
    return trace


def run_jobs(ids,state,books,model):
    job=dict(ids=ids,state=state,books={k:base64.b64encode(books[k]).decode() for k in ids},model=model)
    with tempfile.TemporaryDirectory(dir=ROOT) as d:
        try:
            run=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",str(Path(__file__).resolve())],
                               cwd=d,env=reduced_env(Path(d)),input=canonical(job),capture_output=True,timeout=120)
            check(not run.returncode,"agent subprocess")
            return parse(run.stdout)
        except (ValueError,subprocess.TimeoutExpired,OSError) as e:
            return dict(FLAGS,status="failed",error=type(e).__name__,requests=None,tool_calls=[])


if __name__=="__main__":
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,"isolated execution only")
    sys.stdout.buffer.write(canonical(worker(parse(sys.stdin.buffer.read()))))
