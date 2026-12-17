"""Fresh synthetic handovers for the optional Little Agent workflow. No scoring code."""
from random import Random
from secrets import randbits

from draw import table
from offline import WORK, checksum, write_once


def packing(rng):
    title, item, unit = rng.choice([("朝の朗読会", "朗読カード", "枚"), ("青の祭典", "飾り紐", "本"),
                                   ("月の天文台", "入場バッジ", "個")])
    a, b = rng.sample(["依頼数", "準備数", "引取数"], 2)
    actual = rng.choice([a, b])
    per, extra = rng.randrange(3, 10), rng.randrange(1, 4)
    manual = (f"{item}の対象数を1箱{per}{unit}で梱包します。対象数は0以上の整数で、空欄は保留。"
              f"1{unit}でも余ればもう1箱に入れます。最後に予備として必ず{extra}箱を足します。"
              f"対象数が0でも予備を足します。原票には{a}と{b}があり、どちらを対象数にするかは責任者に確認してください。")
    reply = f"対象数は{actual}を使ってください。もう一つの欄で代用してはいけません。"
    rows = [(f"K{i:02}", number, rng.randrange(3, 52)) for i, number in
            enumerate([0, 1, per-1, per, per+1, 2*per, 43, 97, "", -4, 102, 37], 1)]
    return title, "各伝票に必要な箱数を整数で求める", manual, reply, table(
        rng, ["伝票番号", actual, a if b == actual else b], rows)


def routing(rng):
    title, kind, status = rng.choice([("岩山の劇場", ["楽器", "仮面", "衣装"], ["巡演", "常設", "企画"]),
                                      ("絵本の資料室", ["原画", "印刷物", "下絵"], ["寄贈", "貸出", "返却"])])
    special, tag = rng.choice(kind), rng.choice(status)
    a, b, c = rng.sample(["水色館", "三日月舎", "夕焼け棟", "白雪室"], 3)
    manual = (f"品物は{'・'.join(kind)}のどれか、用途は{'・'.join(status)}のどれか。"
              f"両方必須で、空欄や記載のないものは保留する。品物が{special}かつ用途が{tag}なら「{a}」へ。"
              f"それ以外で用途が{tag}なら「{b}」へ。それ以外は全て「{c}」へ。括弧は名称に含めない。")
    pairs = [(x, y) for x in kind for y in status] + [("", tag), (special, "未記載"), ("予備品", tag)]
    rng.shuffle(pairs)
    rows = [(f"L{i:02}", x, y, rng.choice(status)) for i, (x, y) in enumerate(pairs, 1)]
    return title, "伝票ごとの行先の名称を一つ決める", manual, "", table(
        rng, ["伝票番号", "品物", "用途", "前回の用途"], rows)


def activity(rng):
    title, first, second, unit = rng.choice([("山小屋の備品", "補充", "配布", "本"),
                                            ("海の観察室", "入庫", "持出", "個")])
    rate = rng.randrange(2, 7)
    manual = (f"伝票番号が同じ行はすべて一つの案件の明細です。各行の処理は{first}または{second}。"
              f"数は0以上の整数。処理と数は各行で必須。未知の処理・空欄・負数があれば伝票全体を保留します。"
              f"{first}の行は数1{unit}につき{rate}点増え、{second}の行は数1{unit}につき1点減ります。"
              "増減を全行分足し合わせて整数で返します。答えの負数も有効です。")
    rows = []
    for i, counts in enumerate([(0, 0), (0, 15), (4, 3), (2, rate*2), (7, 0), (8, -1),
                                (12, ""), (6, 9), (9, 9), (1, 7), (7, 35), (15, 2)], 1):
        for name, n in zip([first, second], counts, strict=True):
            rows.append((f"M{i:02}", name, n))
        if i % 3 == 1:
            rows.append((f"M{i:02}", first, rng.randrange(1, 5)))
    rng.shuffle(rows)
    return title, "一つの伝票ごとに点数の増減の合計を求める", manual, "", table(
        rng, ["伝票番号", "処理", f"数（{unit}）"], rows)


def incomplete(rng):
    amount = rng.choice(["加工数", "預り数", "完成数"])
    return ("記念日の催し", "配る枚数を求める",
            f"原票の{amount}に所定の係数を掛けて求める。係数の値は担当者に確認してください。", "",
            table(rng, ["番号", amount], [("N1", 3), ("N2", 5)]))


if __name__ == "__main__":
    for key, generator in zip("klmn", (packing, routing, activity, incomplete), strict=True):
        seed = randbits(64)
        target = WORK / "new" / key
        title, goal, manual, reply, incoming = generator(Random(seed))
        for section, value in (("material", dict(title=title, goal=goal, manual=manual)),
                               ("answer", reply), ("incoming", incoming), ("seed", seed)):
            write_once(target / f"{section}.json", value)
        write_once(target / "seal.json", {k: checksum(target / (k + ".json"))
                                         for k in ("material", "answer", "incoming", "seed")})
        print(key, checksum(target / "seal.json"))
