"""6A. Recheck recorded synthetic tools without querying an agent or a model."""
from home_store import initial,inspect,observe,synthetic
from phase4_io import ROOT,FLAGS,digest,hashed,check,read
from replay_policy import question_actions,revision
from review_response import normalize

CATEGORIES={"unconfirmed":"knowledge_gap","withdrawn":"knowledge_gap",
            "representation_collision":"concept_gap","not_found":"retrieval_failure",
            "missing_instruction":"skill_instruction","wrong_tool_args":"tool_contract",
            "tool_crash":"tool_fault","invalid_json":"model_format","repeat":"inefficient",
            "multiple_eligible":"undecidable","conflict":"undecidable"}


def classify(signals):
    matches={CATEGORIES.get(s,"undetermined") for s in signals}
    return matches.pop() if len(matches)==1 else "undetermined"


def archive():
    output=[]
    path=ROOT/"results/home_trial03/measurement.json"
    for record in read(path)["data"]:
        row=record["decision"]
        cid=row["case_id"]
        log=record["agent"]
        tool,=log["tool_calls"]
        check(log["verified"] and log["agent_ran"] and tool["name"]=="inspect_cases"
              and digest(tool["output"])==tool["output_sha256"] and log["final_answer"]==tool["output"],
              "invalid recorded run")
        data=dict(FLAGS,task="inspect_cases",skill_version="home-fixed-request-v1",
                  tool_version=hashed(ROOT/"home_bridge.py"),input=tool["arguments"],
                  output=tool["output"][cid],subject=cid,evidence=row["source_refs"]["source_sha256"],
                  failure_reason=classify([row["hold_reason"]]) if not row["numeric"] else None,
                  execution_cost=dict(shared_request=log["request_sha256"],seconds=log["seconds"],
                                      inferences=log["requests"],calls=len(log["tool_calls"])),
                  correction=None,outcome=row["numeric"]["result"] if row["numeric"] else "unknown",
                  record_sha256=hashed(path))
        output.append(dict(data,id=digest(data)))
    return output


def replay(trace):
    check(trace["id"]==digest({k:v for k,v in trace.items() if k!="id"}),"trace mismatch")
    check(trace["tool_version"]==hashed(ROOT/"home_bridge.py") and trace["subject"] in trace["input"]["ids"],
          "version or identity mismatch")
    book=observe(synthetic(trace["subject"]))
    check(book["source_sha256"]==trace["evidence"],"source changed")
    row=inspect(book,initial())
    check(digest(row)==trace["output"]["decision_sha256"],"replay divergence")
    return row["numeric"]["result"] if row["numeric"] else "unknown"


def regressions():
    # Reuse actual 3E validators against synthetic faults only.
    fence=chr(96)*3
    _,meta=normalize(fence+'json\n{"value":"ok"}\n'+fence)
    item=dict(observation="lab",gap="position",decision="scope",owner="human",
              changes=True,known=False,outside=False)
    actions=question_actions([item,item])
    before=dict(link="linked",obs="lab",target="via",scope="PAN1",definition_sha256="definition")
    status={k:revision(before,dict(before,link=v,snapshot="new"),"new")["action"]
            for k,v in [("stale","revision_mismatch"),("missing","missing_key"),("conflict","conflict")]}
    return dict(fence=meta["method"],repeated=actions[-1]["category"],**status)
