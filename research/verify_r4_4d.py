"""Post-seal check only. No advance or release operation."""
import argparse
from pathlib import Path

import release_r4_4d as r4
from phase4_io import FLAGS, check, digest, hashed, read
from case_control_4d import run, snapshot_job, verify_record

PIN = "1a1067df6631b4c31fd7b76d98769ac5fb66329dc9421af9e0545fff6eeee760"


def verify_v4(pin):
    check(pin==PIN,"wrong R4 pin")
    w = r4.W
    old,plan = r4.starting_point()
    seal = verify_record(w,r4.SEAL,pin,r4.PARENT)
    check(seal["controller"]==hashed(Path(r4.__file__).resolve()) and
          seal["source_sha256"]==r4.RAW and set(seal["files"])==set(r4.OUTPUTS)
          and seal["stage"]=="V4" and seal["formal_events"]==4 and seal["budget_spent"]==3,
          "R4 controller")
    event = r4.event_only()
    items = tuple(read(w/k) for k in r4.OUTPUTS)
    new,report,baseline,audit = items
    check(digest(new)==r4.head()==seal["snapshot_id"] and digest(baseline)==seal["revision_commitment"]
          and seal["commitment"] is None,"V4 pins")
    result,proof = run(snapshot_job(new,digest(new)))
    check(result==dict(FLAGS,state=new,next=None) and
          r4.material(old,plan,event,result["state"],audit["advance"],proof)==items,"V4 replay")
    check(r4.reject_history(r4.head())==audit["stale_use_and_commit_rejected"],"old head replay")
    check(hashed(w/r4.SEAL)==pin and verify_record(w,r4.SEAL,pin,r4.PARENT)==seal,"seal drift")
    check(r4.starting_point()==(old,plan) and r4.event_only()==event,"parent drift")
    return dict(FLAGS,parent=pin,files={r4.SEAL:pin,**seal["files"]},
                original_controller=seal["controller"],verifier=hashed(Path(__file__).resolve()),
                initial_verification_error="NameError in release_r4_4d.verify_v4 after sealing: event undefined",
                recovery="bind projected event explicitly, restore and compare without advancing",
                verification_advances=0,withdrawal_count=len(new["withdrawn"]),
                replay_result=proof["result"],forecast_matched=report["matched"],
                refused_versions=audit["stale_use_and_commit_rejected"],verified=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify",required=True)
    args = parser.parse_args()
    record = verify_v4(args.verify)
    check(read(r4.W/"r4_verification.json")==record,"verification record drift")
    print("verified",args.verify)
    print("verification record",hashed(r4.W/"r4_verification.json"))
    print("snapshot",r4.head(),"forecast matched",record["forecast_matched"])
