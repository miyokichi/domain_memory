"""Extract anonymous contrasts from confirmed 3A pairs or independent sheet fixtures."""
import argparse
import json
from pathlib import Path
import sys

from context_sources import analyze_confirmed, analyze_pair

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=Path, help="3Aとは独立した合成帳票の入力JSON")
    parser.add_argument("--output", type=Path, default=ROOT / "results/v03b")
    args = parser.parse_args()
    if args.pairs:
        mode, name = "independent_sheets", "predictions.json"
        rows = [analyze_pair(case) for case in read(args.pairs)["cases"]]
    else:
        mode, name = "confirmed_3a", "confirmed.json"
        cases = read(ROOT / "results/v03a/conflicts.json")["confirmed"]["cases"]
        rows = analyze_confirmed(cases, read(ROOT / "examples/v03a/observations.json"))

    report = dict(extractor="B1-B2.v1", mode=mode, cases=rows)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / name).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    for row in rows:
        print(row["case_id"], row["status"], row.get("reason") or row["templates"])
    print(mode, "差分あり", sum(row["status"] == "contrast" for row in rows), "/", len(rows))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
