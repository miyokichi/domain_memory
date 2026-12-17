"""Offline replay of the synthetic material, questions, proposed models and fixed table bindings."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from offline import ROOT, read
from repeat import model_trials

sys.path.insert(0, str(ROOT))
from scripts.discovery.common import digest, require
from scripts.discovery.domain import Domain
from scripts.discovery.mcp import invoke

HERE = Path(__file__).resolve().parent


def frozen(folder, key):
    return read(HERE / folder / (key + ".json"))


def study(key, dm):
    """Do not consult incoming tables or fixed results while forming a candidate."""
    draft = frozen("lessons", key)
    before = read(HERE / "fixed.json")["tasks"][key]
    require(digest(draft) == before["lesson"], "lesson_changed", key)
    data = draft["material"]
    dm.source(data["title"], data["manual"])
    if draft.get("question"):
        invoke(dm, "ask_user", draft["question"])
        dm.source("対話", draft["answer"], "user")
    submitted = invoke(dm, "propose_model", draft["proposal"])
    require(submitted["status"] == "candidate", "failed_proposal", key)
    for check in draft["checks"]:
        info = dm.review()
        out = dm.verify_example(info["version"], info["token"], check["input"], check["expected"])
        require(out["matched"], "local_mismatch", key)
    final = dm.review()
    dm.adopt(final["version"], final["token"])
    active = dm.inspect()["active"]
    require(digest(active) == draft["active_sha256"], "model_changed", key)
    return active


def transfer(key, dm, active, *, local=False):
    """Reproduce the reviewed proposal, or independently try the post-hoc local suggestion."""
    record = read(HERE / "fixed.json")["tasks"][key]
    data = frozen("tables", key)
    require(digest(data) == record["transfer"], "table_changed", key)
    source = dm.source("次の依頼.csv", data["incoming"]["table"])["id"]
    if local:
        args = dict(source=source, version=active["id"], suggest=True)
    else:
        args = data["binding"]
    preview = invoke(dm, "run_table", args)
    require(preview["status"] == "awaiting_mapping" and "runs" not in preview, "not_reviewable", key)
    check = dm.review_mapping(preview["id"])
    # Simulate an operator only for these specific synthetic bindings.
    require(check["binding"]["source"] == source and
            {"header_row": 1, **check["binding"]} == {"header_row": 1, **data["binding"]},
            "mapping_changed", key)
    batch = dm.confirm_mapping(check["id"], check["token"])
    predictions = [{"key": r["key"], "result": r["output"]["result"], "status": r["status"],
                    "reason": r["output"].get("reason"), "rows": r["rows"]} for r in batch["runs"]]
    return batch["id"], predictions


def audit(key, predictions):
    frozen_predictions = frozen("predictions", key)
    record = read(HERE / "fixed.json")["tasks"][key]
    require(digest(frozen_predictions) == record["predictions"], "prediction_file_changed")
    require(predictions == frozen_predictions["m"]["result"]["predictions"], "prediction_changed", key)


def run():
    for local in (False, True):
        for key in "defij":
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "journal.sqlite3"
                active = study(key, Domain(path))
                dm = Domain(path)
                batch, results = transfer(key, dm, active, local=local)
                audit(key, results)
                print("local" if local else "frozen", key, active["id"], len(results), digest(results)[:16])
                if key == "d" and not local:
                    new = list(model_trials(dm, active["id"], batch))
                    baseline = frozen("predictions", "repeat")
                    require(digest(baseline) == read(HERE / "repeat_sha256.json"), "repeated_file_changed")
                    for older, fresh in zip(baseline["m"], new, strict=True):
                        require(older["table_sha256"] == fresh["table_sha256"] and
                                older["results"] == fresh["results"], "repeat_changed")
                    print("replayed", sum(len(v["results"]) for v in new), "cases")
    print("No inference, no official evaluation data.")


if __name__ == "__main__":
    run()
