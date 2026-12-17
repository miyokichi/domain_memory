"""Separate synthetic author. Never imported by the learner or the runtime."""
import json
import sys

from offline import Local, WORK, checksum, write_once

TASKS = {
    "a": "工芸またはイベントの裏方で、1件ごとに2つの整数を使い簡単な計算をする仕事。単純な合計は避ける。"
         "二つの数のうち一方に似た意味の別の欄もある。どの欄を使うかだけ資料で未確定で、担当者の回答で確定する。",
    "b": "小さな施設で、2つまたは3つの日本語の区分で送り先を3種類に振り分ける仕事。優先順のある規則。"
         "全条件が資料に明記済みで回答は空文字。",
    "c": "架空の地域の交換会。1つの受付番号に複数の明細行があり、明細の種類と整数から1つの整数を求める仕事。"
         "集約単位または上限の扱いだけが資料で未確定で、担当者の回答で確定する。"
}
SYSTEM = ("架空の業務を日本語で一つ創作する。資料の読者が正解を一意に計算できるよう、単位、対象外、"
          "境界、欠損時の保留、整数計算の端数、無関係な情報を明確にする。個人情報と実在の固有名詞は不要。"
          "出力はJSONのみ。プログラム、SQL、正解一覧、解説を書かない。")
FORMAT = """
title は業務の固有名。goal は何を判断して何を出すか一文。manual は引き継ぎ資料の本文（300字以内）。
answer は質問されたら担当者が答える不足点と正しい扱い。answer と manual を合わせると業務が完全に確定すること。
request は次に渡す別書式の表の処理依頼（決定規則や答えを含めない）。table は列名行から始まる日本語CSVを改行で区切った文字列。
表は8案件。先頭列の値は T01 から T08 までの案件番号。明細式なら1案件2〜3行。列の表示を資料と少し変える。
必須データの空欄は少なくとも1件、境界も含める。表には正解や規則を書かない。説明文をCSVの中に含めない。"""
FIELDS = ("title", "goal", "manual", "answer", "request", "table")
SCHEMA = {"type": "object", "properties": {k: {"type": "string"} for k in FIELDS},
          "required": list(FIELDS), "additionalProperties": False}


def main():
    model = Local()
    for i, task in enumerate(TASKS):
        folder = WORK / "papers" / task
        if (folder / "seal.json").exists():
            continue
        raw = model.generate(SYSTEM, TASKS[task] + FORMAT, seed=8700+i, temperature=0.65, limit=1700, schema=SCHEMA)
        data = json.loads(raw)
        if set(data) != set(FIELDS) or not all(type(v) is str for v in data.values()):
            raise ValueError("bad format")
        files = {"material": {k: data[k] for k in ("title", "goal", "manual")},
                 "answer": data["answer"], "incoming": {k: data[k] for k in ("request", "table")}}
        for k, v in files.items():
            write_once(folder / (k + ".json"), v)
        seal = {k: checksum(folder / (k + ".json")) for k in files}
        write_once(folder / "seal.json", seal)
        print("sealed", task, checksum(folder / "seal.json"), model.stats[-1], flush=True)


if __name__ == "__main__":
    sys.exit(main())
