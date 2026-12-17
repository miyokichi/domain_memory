"""Replay assisted first models and held drafts without inference. Export synthetic records only."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from offline import checksum, read
from field_transfer import Domain, HERE, LAB, digest, execute, invoke, require, verify
from release import save, verified
from scripts.discovery import composition
from scripts.discovery.common import Problem

PHASES = ("draft", "reply", "compose", "recheck", "corrected", "typed", "assisted")
SEALS = {
    "k": "93853d2bf4ff1e6bafed9fdb8142c3872ef64cd8fd8079c28c611e84daf8bce0",
    "l": "e0b4c416079596742b21428abe404f1eb3d634abd064f8e064db62d3eb0b85ee",
    "m": "fd352cb9c76be3609eb8923eec721b4ca9d6073b8311656b9e6ee024673a9f3e",
    "n": "90a7c00043b28d1b4e0ffb95f155db868230cbcb6877c0bb034d3701f3cc5629",
}


def export():
    manifest = {}
    for key, expected in SEALS.items():
        folder = LAB / key
        require(checksum(folder / "seal.json") == expected, "different_task", key)
        lesson = {"material": verified(folder, "material"), "steps": {}}
        for stage in PHASES:
            path = folder / f"{stage}.json"
            if not path.exists():
                continue
            raw = read(path)
            step = {k: raw[k] for k in ("plan", "assisted", "arguments", "report", "edit", "before") if k in raw}
            if "usage" in raw:
                step["calls"] = [{k: c[k] for k in ("stage", "input_sha256", "input_tokens",
                                                   "sampled_tokens", "seconds")} for c in raw["usage"]]
            if stage == "reply":
                require(key == "k" and "資料の確認箇所" in read(folder / "draft.json")["message"], "no_cue")
                lesson["answer"] = verified(folder, "answer")
            if stage == "draft" and "plan" not in step:
                require("invalid_bound" in raw["message"], "unknown_error")
                step["error"] = "invalid_bound"
            if stage == "compose" and "arguments" not in step:
                if key == "n":
                    require("担当者の回答" in raw["message"] and not step["calls"], "missing_hold")
                    step["error"] = "need_answer"
                else:
                    require("calcation" in raw["message"], "different_error")
                    step["error"] = "unexpected_keys:calcation"
            lesson["steps"][stage] = step
        entry = {"paper": expected}
        if key != "n":
            lesson["approval"] = read(folder / "approved.json")
            data = read(folder / "decisions.json")
            require(digest(data) == read(folder / "fixed.json"), "decisions_changed", key)
            table = {"incoming": verified(folder, "incoming"), "selection": read(folder / "selection.json")}
            save(HERE / "tables" / f"field_{key}.json", table)
            save(HERE / "predictions" / f"field_{key}.json", data)
            entry.update(transfer=digest(table), predictions=digest(data))
        save(HERE / "lessons" / f"field_{key}.json", lesson)
        entry.update(lesson=digest(lesson))
        manifest[key] = entry
    save(HERE / "fields_fixed.json", manifest)


def frozen(key, folder, expected):
    record = read(HERE / folder / f"field_{key}.json")
    require(digest(record) == expected, "unexpected_record", key)
    return record


def study(key, dm, receipt):
    lesson = frozen(key, "lessons", receipt["lesson"])
    paper = lesson["material"]
    dm.source(paper["title"], paper["manual"])
    steps = lesson["steps"]
    require({"draft", "compose"} <= set(steps) <= set(PHASES), "missing_steps", key)
    if "reply" in steps:
        require(composition.confirmation_requests(dm.inspect()), "missing_cue")
        dm.source("担当者の回答", lesson["answer"], "user")
    if key == "n":
        try:
            composition.requests(dm.inspect(), steps["compose"]["plan"])
        except Problem as exc:
            require(exc.code == "need_answer" and not dm.inspect().get("pending") and not dm.inspect()["active"]
                    and "approval" not in lesson, "wrong_hold")
            return None
        raise ValueError("missing coefficient accepted")
    if "recheck" in steps:
        require([c["input_sha256"] for c in steps["compose"]["calls"]] ==
                [c["input_sha256"] for c in steps["recheck"]["calls"]], "different_retry")
    last = None
    for stage in PHASES:
        step = steps.get(stage, {})
        if "arguments" not in step:
            continue
        if "before" in step:
            require(dm.review()["version"] == step["before"], "different_parent")
        invoke(dm, "propose_model", step["arguments"])
        current = dm.review()
        require(current["arguments"] == step["arguments"], "different_arguments")
        if "report" in step:
            report = current["report"]
            report.pop("tests", None)
            require(report == step["report"], "different_check", key + " " + stage)
        last = stage
    approval = lesson["approval"]
    require(last == approval["stage"] and dm.review()["report"]["passed"], "unverified")
    require(verify(dm, approval["examples"]) == approval["active"], "different_model", key)
    return dm.inspect()["active"]


def replay():
    manifest = read(HERE / "fields_fixed.json")
    require(set(manifest) == set(SEALS), "missing_tasks")
    for key, record in manifest.items():
        require(record["paper"] == SEALS[key], "different_source", key)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "model.sqlite3"
            active = study(key, Domain(path), record)
            if not active:
                print(key, "need_answer, no model or transfer")
                continue
            dm = Domain(path)
            packet = frozen(key, "tables", record["transfer"])
            src = dm.source("次の伝票.csv", packet["incoming"])["id"]
            view = invoke(dm, "run_table", dict(source=src, version=active["id"], suggest=True))
            require({k: view[k] for k in ("status", "binding")} == packet["selection"]
                    and view["status"] == "awaiting_mapping" and "runs" not in view, "different_selection", key)
            fresh = dict(binding=view["binding"], assisted=False, rows=execute(dm, view))
            require(fresh == frozen(key, "predictions", record["predictions"]), "different_output", key)
            print(key, active["id"], len(fresh["rows"]), digest(fresh)[:16])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", action="store_true")
    if parser.parse_args().export:
        export()
    replay()
