"""Known development examples. Never imported by a prediction worker."""
import base64
from phase4_io import isolated


def generate(spec):
    return base64.b64decode(isolated("case_excel_4d",["case_excel_4d.py"],spec)["output"],validate=True)


def example(name, purpose=None):
    default, points = {
        "P01": ("P",[("上部","平均値","215"),("底部","平均値","191")]),
        "P02": ("S",[("底部","平均値","205"),("底部","最小値","193")]),
        "P03": ("J",[("上部","最小値","187"),("底部","平均値","194"),("底部","最小値","203")])
    }[name]
    meta = dict(case_id="dev-"+name,source_id="dev-source-"+name,lot_id="dev-lot",
                source_revision="1",product="VIA-SIM",process="CD-CHECK",line="L1",
                purpose=purpose or default,family="A",format_revision="1",mode="N",head="1",
                effective_date="2026-12-01",knowledge_as_of="V0")
    key = [meta["lot_id"],meta["source_revision"]]
    rows = [key+[role,"CD",value,"nm",""] for role,value in
            [("設計値","240"),("ターゲット","220"),("規定下限表示","200")]]
    notes = []
    for i,(pos,stat,value) in enumerate(points):
        mark = f"記{i+1}"
        rows.append(key+["実測","CD",value,"nm",mark])
        notes.append(key+[mark,f"対象Viaの{pos}で測定した{stat}。"])
    return dict(meta=meta,rows=rows,notes=notes,reverse=False)


def dev_events():
    return [dict(event_id="dev-"+key,scope=scope,selector=sel,synthetic=True)
            for key,scope,sel in [("a","PBR1","B"),("b","PBR2","T"),("c","PBR1","T")]]+[
        dict(event_id="dev-w",kind="revoke",target_event_id="dev-c",synthetic=True),
        dict(event_id="dev-l",kind="limit",scope="UAN1",new_rule_id="dev-limit",
             replaces="L1",limit_nm="217",synthetic=True)]


def dev_stages():
    from case_history_4d import initial, apply
    stages = [initial()]
    for event in dev_events():
        stages.append(apply(stages[-1],event))
    return stages


def replay_dev(state):
    from phase4_io import digest
    files = ["case_dev_replay_4d.py","case_scope_4d.py","case_history_4d.py",
             "case_decision_4d.py","resume_case.py","evidence_paths.py"]
    return isolated("case_dev_replay_4d",files,dict(events=state["events"],head=digest(state)))["output"]
