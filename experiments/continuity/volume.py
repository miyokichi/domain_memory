"""Repeated local use and prompt growth on previously disclosed development tasks."""
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.discovery.inputs import REQUESTS, setup
from experiments.discovery.reproduce import confirm_recorded
from experiments.discovery.score import bags, destination, vouchers
from scripts.discovery.common import decode, encode, require
from scripts.discovery.demo import EXAMPLES
from scripts.discovery.domain import Domain
from scripts.discovery.learner import parse_action, prompt


def records(name, start):
    lines = [(EXAMPLES / "incoming" / f"{name}.csv").read_text(encoding="utf-8").splitlines()[0]]
    expected = {}
    for i in range(start, start + 100):
        key = f"record-{i}"
        if name == "folio":
            n, count, tags = i % 52, (3*i + 7) % 96, i % 15
            lines.append(f"{key},{n+5},{tags},{count},{n}")
            expected[key] = bags(n, count, tags)[0]
        elif name == "route":
            row = [("館内", "館外")[i%2], ("無", "有")[(i//2)%2],
                   ("公開", "非公開")[(i//4)%2], ("複製", "原版")[(i//8)%2]]
            lines.append(",".join([key, *row, "備考"]))
            expected[key] = destination(*row)[0]
        else:
            rows = [(i%33, "Q", "受取"), (i%17, "Q", "取消" if i%3 else "受取")]
            lines.extend(f"{key},{n},{s},{action}" for n, s, action in rows)
            expected[key] = vouchers(rows)[0]
    return "\n".join(lines), expected


def length(state, name):
    return len(prompt(state, REQUESTS[name])[1].encode())


def evaluate(name, domain, trials, groups=10):
    raw = next(t for t in trials if t["name"] == name + "_m")["raw"]
    initial = confirm_recorded(domain, name, domain.run_table(**parse_action(raw)["arguments"]))
    times, samples = [], []
    decided = held = 0
    for i in range(groups):
        body, expected = records(name, i*100)
        begin = perf_counter()
        source = domain.source(f"repeat-{i}.csv", body)["id"]
        batch = domain.run_table(version=initial["binding"]["version"], source=source, reuse=initial["id"])
        times.append(round(1000*(perf_counter() - begin)))
        actual = {r["key"]: r["output"]["result"] for r in batch["runs"]}
        require(len(actual) == len(batch["runs"]) and actual == expected, "wrong_result")
        require(not any(r["status"] == "error" for r in batch["runs"]), "model_failed")
        decided += sum(v is not None for v in expected.values())
        held += sum(v is None for v in expected.values())
        if i in (0, 4, groups-1):
            full = domain.inspect()
            compact = domain.inspect(for_learner=True)
            samples.append(dict(cases=(i+1)*100, all_bytes=length(full, name),
                                selected_bytes=length(compact, name)))
    return {"cases": groups*100, "decided": decided, "held": held, "model_calls": 0,
            "ms": sum(times), "ms_per_100": times, "median": median(times), "prompt_size": samples}


if __name__ == "__main__":
    trials = decode((ROOT / "experiments/discovery/trials.json").read_bytes())
    for topic in REQUESTS:
        with TemporaryDirectory() as temp:
            dm = Domain(Path(temp) / "journal.db")
            setup(dm, topic)
            print(topic, encode(evaluate(topic, dm, trials)), flush=True)
