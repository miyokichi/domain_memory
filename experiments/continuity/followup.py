"""Replay the disclosed five handovers after review of the proposed field definitions."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from compose import Domain, OUTPUT, read, simulate, write_once
from score import calls, sha

HERE = Path(__file__).resolve().parent
FIXED = HERE / "field_trials.json"


def exported():
    records = {}
    for key in "defij":
        trials = {}
        for phase in ("", "question", "answer", "compose", "retry"):
            path = OUTPUT / (f"{phase + '-' if phase else ''}{key}.json")
            if path.exists():
                data = read(path)
                # Do not copy original prompts, provider messages or private data.
                trials[phase or "outline"] = data
        records[key] = trials
    return records


def replay(records):
    counts = Counter()
    trials = Counter()
    for key in "defij":
        group = records[key]
        actual = group["compose"]
        handover = read(HERE / "lessons" / f"{key}.json")
        manual = handover["material"]["manual"]
        if actual["material"]["manual"] != manual or actual["material"].get("answer") != handover.get("answer"):
            raise ValueError("material changed")
        for phase, data in group.items():
            usage = data["usage"]
            counts.update(calls(usage if isinstance(usage, list) else [usage]))
            if phase not in ("compose", "retry"):
                continue
            with TemporaryDirectory() as tmp:
                dm = Domain(Path(tmp) / "study.sqlite3")
                report = simulate(dm, actual["material"], actual["fields"], actual["table"],
                                  data["sql"], actual["tests"])
            if report != data["checks"]:
                raise ValueError(f"{key} {phase} outcome changed")
            status = "pass" if report["passed"] else "failed"
            print(key, phase, status)
            trials[phase, status] += 1
    if trials != {("compose", "pass"): 4, ("compose", "failed"): 1, ("retry", "failed"): 1}:
        raise ValueError("missing trial")
    print("total", dict(counts))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--export", action="store_true")
    if parser.parse_args().export:
        data = exported()
        replay(data)
        write_once(FIXED, {"sha256": sha(data), "records": data})
    else:
        data = read(FIXED)
        if sha(data["records"]) != data["sha256"]:
            raise ValueError("field trial changed")
        replay(data["records"])
