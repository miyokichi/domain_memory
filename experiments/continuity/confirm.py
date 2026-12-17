"""Review only the proposed columns. No baseline predictions are displayed or scored."""
import argparse
import sys

from offline import WORK, checksum, read, write_once
from local_review import open_domain
from scripts.discovery.common import decode, digest, encode, require
from scripts.discovery.present import mapping_text
from scripts.discovery.tables import read_header


def review(key, decision):
    folder = WORK / "forecast" / key
    seal = folder / "seal.json"
    require(not seal.exists() and all((folder / f"{m}.json").exists() for m in "abm"), "not_reviewable")
    receipt = read(WORK / "approved" / (key + ".json"))
    dm = open_domain(key, receipt["round"])
    state = dm.inspect()
    require(receipt["active_sha256"] == digest(state["active"]), "model_changed")
    source = state["sources"][-1]
    require(source["title"] == "次の依頼.csv", "missing_table")
    offered = read(folder / "m.json")["result"]
    if "id" in offered:
        preview = dm.review_mapping(offered["id"])
        require(preview["binding"] == offered["binding"], "changed_mapping")
    else:
        preview = None
    if decision is None:
        if preview:
            print(mapping_text(preview))
        else:
            print(encode(offered))
            print(source["id"], list(read_header(source)[0]))
            model = state["active"]["model"]
            print(encode(model["inputs"] + model.get("items", [])))
        return
    assisted = "corrected" in decision
    if assisted:
        args = dict(decision["corrected"], source=source["id"], version=state["active"]["id"])
        # Explicitly supplied by the synthetic operator, never inferred from expected results.
        replacement = dm.run_table(**args)
        preview = dm.review_mapping(replacement["id"])
        require(preview["binding"] == args, "correction_changed")
    elif preview:
        require([preview["id"], preview["token"]] == decision.get("accept"), "not_reviewed")
    else:
        require(decision.get("abstain"), "no_mapping")
    data = {"operator_correction": assisted, "predictions": []}
    if preview:
        batch = dm.confirm_mapping(preview["id"], preview["token"])
        data.update(binding=batch["binding"], batch=batch["id"], predictions=[
            {"key": r["key"], "result": r["output"]["result"], "status": r["status"],
             "reason": r["output"].get("reason"), "rows": r["rows"]} for r in batch["runs"]])
    write_once(folder / "decisions.json", data)
    write_once(seal, {m: checksum(folder / (m + ".json")) for m in ("a", "b", "m", "decisions")})
    print("frozen", key, checksum(seal))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("key", choices=tuple("abcdefghij"))
    parser.add_argument("--decide", action="store_true")
    args = parser.parse_args()
    review(args.key, decode(sys.stdin.buffer.read()) if args.decide else None)
