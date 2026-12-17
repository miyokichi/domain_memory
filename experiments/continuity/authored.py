"""One fresh draw per input shape. The local author chooses all decision logic."""
import json
from random import Random
from secrets import randbits

from draw import table
from fiction import fields
from offline import Local, WORK, checksum, write_once


def issue_numeric(local, rng):
    job = json.loads(local.generate(
        "あなたは架空の商店の担当者です。店の名前、どんな仕事か、独自の数量計算のルールを一つ創作してください。"
        "すべて日本語で。title は店名、input は数える物の名前だけ、output は求める数の名前、"
        "rule は仕事場に掲示する短い文章です。読んだ人が迷わず計算できるよう、実際の数値を明記してください。",
        "1注文につき一つの対象個数だけから、一つの整数を求めます。対象個数は0から60までのどの整数でも"
        "処理できます。他の条件、注意事項、例、プログラムは書きません。",
        seed=871, temperature=0.45, limit=400, schema=fields("title", "input", "output", "rule")))
    n, out = job["input"], job["output"]
    a, b = ["仮の" + n + "数", "最終の" + n + "数"]
    chosen, other = rng.sample([a, b], 2)
    goal = f"番号ごとの{out}を整数で出す"
    manual = (f"この仕事は{n}の対象個数と{out}を扱います。" + job["rule"] +
              f" 対象個数は0から60までの整数です。{a}、{b}のどちらを対象個数にするかは担当者に確認してください。"
              "対象個数が欠けるか範囲外なら保留します。")
    answer = f"今回は必ず「{chosen}」を対象個数として使います。「{other}」は計算に使いません。"
    rows = [(f"T{i:02}", count, rng.randint(0, 60)) for i, count in enumerate(
        [0, 1, 2, 3, 5, 8, 13, 21, 60, "", 75, -2], 1)]
    return job["title"], goal, manual, answer, table(rng, ["番号", chosen, other], rows)


def issue_labels(local, rng):
    job = json.loads(local.generate(
        "あなたは架空の展示会の係員です。新しい受付の仕事を日本語で創作してください。"
        "title は催しの名前。x と y は別々の分類項目名、a と b は x の具体的な区分名、"
        "c と d は y の具体的な区分名。rule は受付係向けの短い手順書です。",
        "2つの項目がそれぞれ2通りなので組み合わせは4通りです。各組み合わせで案内する場所の具体的な名称を"
        "4通りすべて手順書に明記してください。申請者の氏名や追加条件は不要です。",
        seed=872, temperature=0.4, limit=520, schema=fields("title", "x", "a", "b", "y", "c", "d", "rule")))
    x, a, b, y, c, d = [job[k] for k in ("x", "a", "b", "y", "c", "d")]
    manual = (f"{x}は「{a}」「{b}」、{y}は「{c}」「{d}」のどちらかです。"
              "どちらも必須です。空欄や記載のない区分は保留してください。" + job["rule"])
    goal = "番号ごとに案内する場所の名前だけを一つ返す"
    pairs = [(v, w) for v in (a, b) for w in (c, d)] * 2 + [("", c), (b, ""), ("未登録", d), (a, "未登録")]
    rng.shuffle(pairs)
    rows = [(f"T{i:02}", v, w, rng.choice([c, d])) for i, (v, w) in enumerate(pairs, 1)]
    return job["title"], goal, manual, "", table(rng, ["番号", x, y, "以前の" + y], rows)


if __name__ == "__main__":
    author = Local()
    for key, function in (("i", issue_numeric), ("j", issue_labels)):
        path = WORK / "papers" / key
        if (path / "seal.json").exists():
            continue
        seed = randbits(128)
        title, goal, manual, answer, data = function(author, Random(seed))
        files = dict(material=dict(title=title, manual=manual, goal=goal), answer=answer,
                     incoming=dict(request=goal + "ようにお願いします。", table=data), seed=seed)
        for section, value in files.items():
            write_once(path / (section + ".json"), value)
        write_once(path / "seal.json", {s: checksum(path / (s + ".json")) for s in files})
        print("sealed", key, checksum(path / "seal.json"), author.stats[-1], flush=True)
