"""Draw additional synthetic tasks. No learner imports this generator or its seed."""
import csv
from io import StringIO
from random import Random
from secrets import randbits

from offline import WORK, checksum, write_once


def table(rng, header, rows):
    order = rng.sample(range(1, len(header)), len(header)-1)
    out = StringIO()
    writer = csv.writer(out, lineterminator="\n")
    for row in [header, *rows]:
        writer.writerow([row[0]] + [row[i] for i in order])
    return out.getvalue().strip()


def points(rng):
    topic, item, unit = rng.choice([("朝霧の版画工房", "版画", "枚"), ("波音の製本室", "小冊子", "冊"),
                                    ("風の森ふれあい園", "苗木", "本"), ("港の陶房", "器", "個")])
    rate, limit, bonus = rng.randint(2, 8), rng.randint(8, 23), rng.randint(2, 15)
    field, second = rng.sample(["搬入", "受領"], 2)
    goal = f"伝票ごとに{item}の協力点を整数で求める"
    manual = (f"協力点は対象数1{unit}につき{rate}点です。対象数が{limit}{unit}以上なら合計に一度だけ{bonus}点を加算します。"
              f"帳票には{field}数と{second}数があります。対象数がどちらかは責任者に確認してください。"
              f"対象数は0以上の整数。対象数の空欄は保留。他方の数は計算に使いません。")
    actual, ignored = rng.sample([field, second], 2)
    reply = f"対象数は必ず{actual}数です。{ignored}数は使いません。{actual}数が空欄なら保留です。"
    rows = [(f"T{i:02d}", value, rng.randint(0, 42) if i != 7 else "") for i, value in
            enumerate((0, 2, limit-1, limit, limit+1, 45, 7, "", 3, 31, -1, 22), 1)]
    return (topic, goal, manual, reply, "伝票番号ごとに協力点を出してください。",
            table(rng, ["伝票番号", f"当日{actual}数（{unit}）", f"当日{ignored}数（{unit}）"], rows))


def route(rng):
    topic, field, labels = rng.choice([
        ("星の劇場", "品目", ["台本", "衣装", "楽譜"]), ("北村の展示室", "品目", ["額縁", "芳名帳", "看板"]),
        ("空色の広場", "備品", ["椅子", "旗", "照明"])])
    zones = rng.sample(["白", "赤", "緑", "青"], 3)
    reserved = rng.choice(labels)
    priority = rng.choice(zones)
    special, first, ordinary = rng.sample(["点検台", "受付", "事務室", "控室", "倉庫"], 3)
    goal = "受付番号ごとの引渡先を一つの名称で答える"
    manual = (f"{field}は{'・'.join(labels)}、識別札は{'・'.join(zones)}のいずれか。両欄とも必須です。"
              f"空欄やリスト以外の値は必ず保留です。まず札が{priority}なら{field}に関係なく「{first}」へ。"
              f"残りは{field}が{reserved}なら「{special}」、それ以外は「{ordinary}」へ。出力は括弧を除いた名称のみ。")
    pairs = [(item, color) for item in labels for color in zones] + [("", priority), (reserved, ""), ("未登録", priority)]
    rng.shuffle(pairs)
    data = [(f"T{i:02d}", a, b, rng.choice(zones)) for i, (a, b) in enumerate(pairs, 1)]
    return (topic, goal, manual, "", "受付番号ごとに引渡先を決めてください。",
            table(rng, ["受付番号", "現品の" + field, "識別札の色", "過去の札の色"], data))


def aggregate(rng):
    topic, first, second, unit = rng.choice([
        ("水辺の園芸会", "草花", "果樹", "鉢"), ("月見の手芸室", "絹糸", "綿糸", "巻"),
        ("花舟の文具市", "便箋", "葉書", "束")])
    a, b = rng.sample(range(2, 9), 2)
    cap = rng.randint(19, 52)
    goal = "受付番号ごとに合算後の交換点を求める"
    manual = (f"同じ受付番号は1件です。各明細の種類別に、{first}は1{unit}{a}点、{second}は1{unit}{b}点で、"
              f"数量を掛けた点を受付番号ごとに合計して整数で返します。点数に上限があるかは担当者に聞いてください。"
              f"数量は0以上の整数。全行で種類と数量は必須。空欄、未知の種類や負の数が1行でもあれば受付番号全体を保留。")
    reply = f"1件の上限は{cap}点です。全行の合計が{cap}点を超えたら{cap}点とし、明細ごとの上限はありません。"
    rows = []
    for i, values in enumerate([(0, 0), (1, 1), (2, 4), (3, 2), (19, 22), (1, 38), ("", 3),
                                (5, -1), (4, 6), (3, 5), (2, 0), (6, 2)], 1):
        for kind, n in zip((first, second), values, strict=True):
            rows.append((f"T{i:02d}", kind, n))
    rng.shuffle(rows)
    return (topic, goal, manual, reply, "受付番号別の交換点を計算してください。",
            table(rng, ["受付番号", "現品の種類", f"数量（{unit}）"], rows))


if __name__ == "__main__":
    for key, generate in zip("def", (points, route, aggregate), strict=True):
        folder = WORK / "papers" / key
        seed = randbits(128)
        title, goal, manual, answer, request, sheet = generate(Random(seed))
        files = dict(material=dict(title=title, goal=goal, manual=manual), answer=answer,
                     incoming=dict(request=request, table=sheet), seed=seed)
        for section, obj in files.items():
            write_once(folder / (section + ".json"), obj)
        write_once(folder / "seal.json", {s: checksum(folder/(s + ".json")) for s in files})
        print("sealed", key, checksum(folder / "seal.json"))
