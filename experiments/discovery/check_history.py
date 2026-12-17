"""Offline analysis of the fourth task. No other provider request is made."""
from itertools import product
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiments.discovery.reproduce import verify_receipt
from scripts.discovery.common import decode, require
from scripts.discovery.demo import replay, story
from scripts.discovery.domain import Domain
from scripts.discovery.engine import calculate

RECORDS = ("差替", "校正", "確認")


def oracle(rows):
    if len({row["seq_no"] for row in rows}) != len(rows):
        return None
    stage = "原稿待ち"
    for line in sorted(rows, key=lambda r: r["seq_no"]):
        if line["record"] == "差替":
            stage = "確認待ち"
        elif line["record"] == "確認" and stage == "確認待ち":
            stage = "印刷へ"
    return stage


def main():
    last = decode(Path(__file__).with_name("last-trial.json").read_bytes())
    require(last["number"] == 20 and last["connection"]["requests"] == 1, "wrong_attempt")

    def observe(n, state, request, correction, raw):
        require(n == 20 and not correction, "unexpected_retry")
        verify_receipt(last, dict(state=state, request=request), raw)

    with TemporaryDirectory() as temp:
        domain = Domain(Path(temp) / "history.db")
        replay(domain, story("proof"), observe=observe)
        first, second = domain.review("p3"), domain.review("p4")
        require(not first["report"]["passed"] and len(first["report"]["failures"]) == 6,
                "original_failure_not_reproduced")
        require(second["repair_of"] == "p3" and second["report"]["passed"], "binding_failed")
        old, new = first["arguments"], second["arguments"]
        require(old["tests"] == new["tests"] and old["model"]["rules"] == new["model"]["rules"]
                and old["model"]["inputs"] == new["model"]["items"] and not new["model"]["inputs"]
                and new["model"]["sql"] == "WITH job AS (SELECT * FROM items)\n" + old["model"]["sql"],
                "unexpected_edits")
        model = new["model"]
    sequences = comparisons = duplicates = 0
    for length in range(8):
        for words in product(RECORDS, repeat=length):
            rows = [{"seq_no": 3*n+2, "record": value} for n, value in enumerate(words)]
            sequences += 1
            for lines in [rows, list(reversed(rows))] if length > 1 else [rows]:
                result = calculate(model, {"items": lines})
                require(result["result"] == oracle(lines), "wrong_state", words)
                comparisons += 1
    for left, right in product(RECORDS, repeat=2):
        same = [dict(seq_no=4, record=v) for v in (left, right)]
        result = calculate(model, {"items": same})
        require(result["result"] is None and result["basis"] == "r1", "duplicate_not_held")
        duplicates += 1
    require(calculate(model, {})["reason"] == "missing_input", "missing_table_not_held")
    require(calculate(model, {"items": []})["result"] == "原稿待ち", "empty_table")
    print("初回は6例失敗。列の対応だけを補正して6例通過。")
    print("通番に欠番のある履歴", sequences, "通り、逆順を含め", comparisons, "件一致。重複保留",
          duplicates, "件、未着と空表を区別。")


if __name__ == "__main__":
    main()
