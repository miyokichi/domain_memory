"""Seal and replay DM-4D-1.0 fit only. No workbook, responder or scoring inputs."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

import release_r1_4d as r1
import release_r2_4d as r2
import release_r3_4d as r3
import release_r4_4d as r4
import release_r5_4d as r5
from phase4_io import FLAGS, ROOT, canonical, check, digest, hashed, read, verify
from case_control_4d import WORKER, atomic, run, snapshot_job, verify_record
from case_scope_4d import DOMAIN, POLICIES
from demo_cases_4d import code_hashes

W = r5.W
PARENT = "34961043626e58da0b1b98d090a4c1f99195500a23190c04e369822be67c46d7"
SEAL = "fit_seal.json"
OUTPUTS = ("history.json","candidates.json","prediction_code.json","fit_audit.json")
CONTROLLERS = (r1,r2,r3,r4,r5)


def encoded_hash(obj):
    return sha256(canonical(obj)+b"\n").hexdigest()


def archive():
    """Only explicit sealed dependencies. No path discovery."""
    protocol = verify(W,"protocol_seal.json")
    check(hashed(W/"protocol_seal.json")==r1.PROTOCOL and protocol["code"]==code_hashes()
          and protocol["python"]==sys.version.split()[0],"protocol, code or runtime drift")
    files = dict(protocol["files"])
    files["protocol_seal.json"] = r1.PROTOCOL
    pins = [module.PARENT for module in CONTROLLERS]+[PARENT]
    program = read(W/"protocol.json")
    check(program["worker"]==["phase4_io.py",*WORKER] and program["policies"]==POLICIES
          and program["domain"]==DOMAIN,"prediction contract drift")
    code = dict(protocol["code"])
    stages = []
    for n,pin in enumerate(pins):
        name = f"r{n}_seal.json" if n else "initial_seal.json"
        seal = verify_record(W,name,pin,pins[n-1] if n else r1.PROTOCOL)
        check(seal["stage"]==f"V{n}" and seal["formal_events"]==n and
              seal["budget_spent"]==min(3,n) and seal["transfer_released"] is False and
              seal["scoring_released"] is False and all(seal[k] is v for k,v in FLAGS.items()),
              "stage boundaries")
        if n:
            module = CONTROLLERS[n-1]
            path = Path(module.__file__).resolve()
            check(path.parent==ROOT and hashed(path)==seal["controller"] and
                  seal["source_sha256"]==module.RAW,"controller drift")
            code[path.name] = seal["controller"]
        check(not set(seal["files"]).intersection(files),"duplicate archive key")
        files[name] = pin
        files.update(seal["files"])
        stages.append(seal)
    recovery = verify_record(W,"r4_verification.json",r5.RECOVERY,r5.PARENT)
    check(recovery["verified"] and recovery["verification_advances"]==0 and
          hashed(ROOT/"verify_r4_4d.py")==recovery["verifier"],"R4 recovery")
    code["verify_r4_4d.py"] = recovery["verifier"]
    code[Path(__file__).name] = hashed(Path(__file__).resolve())
    files["r4_verification.json"] = r5.RECOVERY
    return files,code,stages


def check_worker(audit,worker_code,job,result):
    r1.validate_audit(audit,job,result)
    pins = dict(worker_code,**{"input.json":encoded_hash(job)})
    check(audit["reads"]==sorted(pins) and audit["hashes"]==pins and
          all(audit[k] is v for k,v in FLAGS.items()),"worker read or content mismatch")


def stage_history(stages,worker_code):
    history,policies,proofs = {},{},{}
    previous = previous_question = None
    for n,seal in enumerate(stages):
        label = f"V{n}"
        state = read(W/(label+".json"))
        pin = digest(state)
        check(pin==seal["snapshot_id"] and state["stage"]==label and len(state["events"])==n
              and state["confirmation_count"]==min(n,3) and
              state["parent"]==(digest(previous) if n else None),"snapshot chain")
        plan = read(W/f"before_Q{n+1}.json") if n<3 else None
        check(seal["commitment"]==(digest(plan) if plan else None),"question pin")
        # A fresh interpreter receives only the historical prefix for this stage.
        job = snapshot_job(state,pin)
        result,proof = run(job)
        check(result==dict(FLAGS,state=state,next=plan),"restored state or question differs")
        check_worker(proof,worker_code,job,result)
        if n==0:
            check(read(W/"initial_audit.json")["workers"]==[proof,proof],"initial replay")
        else:
            audit = read(W/f"r{n}_audit.json")
            check(audit["restore"]==proof and audit["parent"]==seal["parent"] and
                  audit["source_sha256"]==seal["source_sha256"],"restore audit")
            entry = state["events"][-1]
            check(state["events"][:-1]==previous["events"] and entry["sequence"]==n,
                  "changed event prefix")
            event = {k:v for k,v in entry.items() if k not in ("sequence","fixed","question","commitment")}
            check(digest(event)==audit["event_digest"] and sorted(event)==audit["projected_fields"],
                  "semantic projection drift")
            # Reconstruct the prior input hash only. Do not execute an advance.
            request = dict(action="advance",state=previous,head=digest(previous),event=event,
                           commit=stages[n-1]["commitment"])
            check_worker(audit["advance"],worker_code,request,result)
            if n<=3:
                args = [previous,previous_question,event,state]
                if n<3:
                    args.append(plan)
                report = CONTROLLERS[n-1].compare(*args)
                check(report==read(W/f"after_Q{n}.json"),"question outcome mismatch")
            elif n==4:
                forecast = read(W/"before_R4.json")
                check(digest(forecast)==stages[3]["withdrawal_commitment"] and
                      forecast==r3.withdrawal_forecast(previous) and
                      r4.compare(previous,forecast,event,state)==read(W/"after_R4.json"),
                      "withdrawal forecast mismatch")
            else:
                baseline = read(W/"before_R5.json")
                check(digest(baseline)==stages[4]["revision_commitment"] and
                      r5.material(previous,baseline,event,state,audit["advance"],proof)==
                      (state,read(W/"after_R5.json"),audit),"revision impact mismatch")
        votes = r1.projections(state)
        check(set(votes)==set(POLICIES) and all(set(d)==set(DOMAIN) for d in votes.values()),
              "incomplete projection")
        policies[label] = dict(snapshot_id=pin,policies=votes)
        history[label] = dict(snapshot_id=pin,parent=state["parent"],events=state["events"],
                              active=r4.active(state),withdrawn=state["withdrawn"],limits=state["limits"],
                              rules=state["rules"],questions_spent=state["confirmation_count"],
                              confirmed_states=state["confirmed_state_count"],
                              additional_coverage=state["additional_coverage"],next_question=plan,
                              projections=digest(votes),current=n==5)
        proofs[label] = proof
        previous,previous_question = state,plan
    check(len(history)==6 and r5.head()==digest(previous),"latest head")
    return history,policies,proofs


def assemble():
    files,code,stages = archive()
    check(r5.verify_v5(PARENT)==stages[-1],"R5 replay")
    worker_code = {k:code[k] for k in ["phase4_io.py",*WORKER]}
    history,policies,proofs = stage_history(stages,worker_code)
    check((files,code,stages)==archive(),"drift during replay")
    common = dict(FLAGS,parent=PARENT)
    outputs = {
        "history.json":dict(common,stages=history,
                            questions=[dict(before=f"before_Q{i}.json",after=f"after_Q{i}.json")
                                       for i in range(1,4)],
                            withdrawal=["before_R4.json","after_R4.json"],
                            revision=["before_R5.json","after_R5.json"]),
        "candidates.json":dict(common,domain=DOMAIN,methods=POLICIES,stages=policies),
        "prediction_code.json":dict(common,worker=worker_code,controller="case_control_4d.py",
                                    controller_sha256=code["case_control_4d.py"],
                                    python=sys.version.split()[0],flags=["-I","-S","-B","-X","utf8"],
                                    contract_sha256=files["protocol.json"]),
        "fit_audit.json":dict(common,replays=proofs,stage_count=len(proofs),policy_stages=30,
                              scope_projections=960,raw_transport_in_worker=False,events_applied_during_fit=0,
                              restored_in_fresh_process=True,stale_use_rejected=r5.reject_old(r5.head()),
                              current=history["V5"]["snapshot_id"],external_requests=0,
                              prior_verification=files["r4_verification.json"],protected=read(W/"preservation.json"),
                              transfer_cases_evaluated=0,scored=False),
    }
    check(tuple(outputs)==OUTPUTS and not set(outputs).intersection(files),"fit file collision")
    files.update({k:encoded_hash(v) for k,v in outputs.items()})
    seal = dict(common,protocol=r1.PROTOCOL,files=files,code=code,worker=worker_code,
                stage="fit",fit_sealed=True,formal_events=5,questions=3,withdrawals=1,revisions=1,
                snapshots={k:v["snapshot_id"] for k,v in history.items()},policies=list(POLICIES),
                replay_workers_exited=all(v["exited"] for v in proofs.values()),
                transfer_released=False,scoring_released=False,completed=False)
    return outputs,seal


def freeze():
    check(not any((W/k).exists() for k in (*OUTPUTS,SEAL)),"fit already staged or sealed")
    items,seal = assemble()
    check((items,seal)==assemble(),"independent fit replay differs")
    for name,item in items.items():
        check(atomic(W,name,item)==seal["files"][name],"staged content")
    check(all(hashed(W/k)==h for k,h in seal["files"].items()) and
          all(hashed(ROOT/k)==h for k,h in seal["code"].items()),"material changed before seal")
    return atomic(W,SEAL,seal)


def verify_fit(pin):
    seal = verify_record(W,SEAL,pin,PARENT)
    check(all(hashed(ROOT/k)==h for k,h in seal["code"].items()),"executable drift")
    items,recomputed = assemble()
    check(encoded_hash(recomputed)==pin and seal==recomputed,"fit seal mismatch")
    check(all(hashed(W/k)==encoded_hash(v) for k,v in items.items()) and
          verify_record(W,SEAL,pin,PARENT)==seal,"fit output mismatch")
    print("verified",pin,"files",len(seal["files"]),"code",len(seal["code"]),"worker",len(seal["worker"]))
    for k in OUTPUTS:
        print(k,seal["files"][k])


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze",action="store_true")
    mode.add_argument("--verify",metavar="FIT_SHA256")
    args = parser.parse_args()
    verify_fit(freeze() if args.freeze else args.verify)
