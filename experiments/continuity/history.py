"""Synthetic checks for recognized updates and long histories. No LLM or original data."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from offline import ROOT

sys.path.insert(0, str(ROOT))
from scripts.discovery.common import require
from scripts.discovery.domain import Domain
from scripts.discovery.learner import prompt
from scripts.discovery.mcp import invoke
from scripts.discovery.revisions import suspect


def begin(dm):
    statement = "得点は本数の2倍。対象は手作りの旗だけ。"
    rule = dict(id="r", claim=statement, citations=[dict(source=dm.source("配点", statement)["id"], quote=statement)])
    proposed = dm.propose_model(base="new", reason="合成試験", answers=[],
        model={"purpose": "旗の得点", "scope": "手作りの旗",
               "inputs": [dict(name="n", type="integer", meaning="旗の本数", min=0)],
               "rules": [rule], "sql": "SELECT n * 2 AS result, 'r' AS basis FROM job"},
        tests=[dict(id=f"t{i}", input={"n": i}, expect=dict(result=2*i, basis="r")) for i in (1, 2)])
    require(proposed["status"] == "candidate", "failed")
    version = proposed["id"]
    dm.verify_example(version, dm.review()["token"], {"n": 5}, 10)
    dm.adopt(version, dm.review()["token"])
    return version


def notices(active):
    positive = [
        ("user", "対話", "得点は本数の３倍。"),
        ("user", "対話", "今日から本数を三倍に変更。"),
        ("user", "対話", "来月より一律３点になります。"),
        ("user", "対話", "金曜日限定の特例は終了しました。"),
        ("user", "対話", "以後は旗の本数を3倍にしてください。"),
        ("user", "対話", "換算単位を本から束に切り替えます。"),
        ("user", "対話", "明日から2倍ではなく3倍です。"),
        ("document", "配点", "対象に紺色のテープも含みます。"),
        ("document", "案内.txt", "前回の配点は失効します。"),
        ("relay", "規定", "加算はしません。"),
        ("relay", "追補", "配点基準を見直し、次回から一律5点とする。"),
        ("document", "改訂.csv", "区分,倍率\n旗,3"),
    ]
    negative = [
        ("user", "対話", "旗が3本です。"),
        ("user", "対話", "本数を2本から3本に訂正します。"),
        ("user", "対話", "F-3 の本数を7本に変更してください。"),
        ("user", "対話", "担当者が変更になりました。"),
        ("user", "対話", "先週の集計を見せてください。"),
        ("user", "対話", "得点は本数の2倍。"),
        ("user", "対話", "来月の休業日はいつですか。"),
        ("document", "受付.csv", "受付番号,本数\nX,3"),
        ("document", "受付.tsv", "受付番号\t本数\nX\t3"),
        ("relay", "当日分.csv", "受付番号,本数\nX,3"),
        ("document", "席次の例", "Aは前方、Bは後方に着席。"),
        ("document", "当日の会場図.pdf", "舞台から向かって左側。"),
    ]
    for labels, expected in ((positive, True), (negative, False)):
        missed = [i+1 for i, (kind, title, body) in enumerate(labels) if bool(suspect(
                  {"active": active}, dict(kind=kind, title=title, text=body))) != expected]
        print("revision" if expected else "unrelated", f"{len(labels)-len(missed)}/{len(labels)}",
              "missed" if expected else "held", missed)
        yield missed


def check(dm, version):
    missed, unnecessary = notices(dm.inspect()["active"])
    # A disputed early case and an observation remain important among many other cases.
    def case(i):
        source = dm.source(f"記録{i}.csv", f"番号,本数\nF-{i},{i}")["id"]
        preview = dm.run_table(version=version, source=source, key="番号", columns={"n": "本数"})
        view = dm.review_mapping(preview["id"])
        row = dm.confirm_mapping(view["id"], view["token"])["runs"][0]
        require(row["output"]["result"] == 2*i, "case_mismatch")
        return source, row["id"]
    retained = {"s1"}
    first, early = case(1)
    retained.add(first)
    for i in range(2, 32):
        latest, _ = case(i)
    retained.add(latest)
    complaint = "F-1 の集計を再確認してください。"
    ref = dm.source("受付からの指摘", complaint, "user")["id"]
    retained.add(ref)
    issue = dm.report_error(run=early, source=ref, quote=complaint, question="F-1は何本ですか。")
    unrelated = []
    for i in range(30):
        memo = dm.source(f"座席メモ{i}.txt", f"更新連絡{i}\n" + "当日の座席は受付で決まります。"*125)["id"]
        unrelated.append(memo)
        dm.dismiss_revision(memo, "座席の話であり旗の配点に関係しないと確認")
    problem = "旗の本数は複数回参加した場合にどう扱いますか。"
    memo = dm.source("相談", problem, "user")["id"]
    dm.scope_revision(memo, "確認中", {})
    dm.dismiss_revision(memo, "規定の変更はないが説明を要する")
    retained.add(memo)
    question = dm.ask_user(purpose="本数の照会", concepts=["旗と参加回数"],
        observations=[dict(source=memo, quote=problem)], missing="回数の扱い", question=problem)
    change = dm.source("新配点", "改訂。得点は本数の3倍。")["id"]
    retained.add(change)
    state = invoke(dm, "inspect_domain", {})
    packet = prompt(state, "資料をもとに変更と未解決の点を確認してください。")[1]
    whole = dm.inspect()
    full = prompt(whole, "資料をもとに変更と未解決の点を確認してください。")[1]
    raw_ids = {s["id"] for s in whole["sources"]}
    sent = {s["id"] for s in state["sources"]}
    n = len(packet.encode("utf-8"))
    print("full", len(raw_ids), len(full.encode("utf-8")), "learner", len(sent), n,
          "bytes, required retained", len(sent & retained), "/", len(retained))
    require(state["questions"][0]["id"] == question["id"] and
            state["issues"][0]["id"] == issue["id"] and state["revisions"][0]["source"] == change and
            retained <= sent and set(unrelated) <= raw_ids, "context_lost")
    dm.scope_revision(unrelated[0], "再調査", {})
    require(unrelated[0] in {s["id"] for s in dm.inspect(for_learner=True)["sources"]}, "not_restored")
    require(sent == retained and n < 128000, "unnecessary_context")
    require(not missed and unnecessary == [11, 12], "change_detection_drift")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        domain = Domain(Path(tmp) / "development.sqlite3")
        check(domain, begin(domain))
