"""One disposable, human-only synthetic case dialogue. No agent write tools."""
import argparse
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import home_store as db
from phase4_io import check, digest

TASK = "A01の主寸法を根拠付きで判定してください。"
POSITIONS = {"B": "底部", "T": "上部"}


@contextmanager
def temporary_profile():
    check(db.BASE.resolve() == db.BASE, "profile redirection")
    db.BASE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dialog_", dir=db.BASE) as folder:
        yield Path(folder).name


def choice(reply):
    text = reply.strip().removesuffix("。")
    return next((key for key, label in POSITIONS.items()
                 if text in (label, "このケースは" + label)), None)


def binding(book, row):
    return dict(case_id=book["case_id"], lot=book["lot_id"], source=book["source_id"],
                revision=book["source_revision"], sha=book["source_sha256"],
                scope=row["scope"], snapshot=row["snapshot_id"], evidence=digest(book))


def decide_once(book, state, row, fact):
    """Never persist or return a scope-wide rule. Consume it on one pinned book."""
    check(binding(book, row) == fact["binding"], "changed case")
    check(row["hold_reason"] == "unconfirmed", "case not awaiting confirmation")
    position = fact["position"]
    check(position in POSITIONS, "invalid position")
    event = dict(event_id="case-" + digest(fact), synthetic=True,
                 scope=row["scope"], selector=position)
    result = db.inspect(book, db.apply(state, event))
    check(result["grounded"] and result["numeric"], "insufficient basis")
    required = {"confirmation:" + event["event_id"], "source:" + book["source_sha256"],
                "obs:" + result["selected_observation_id"],
                "rule:" + state["limits"][row["scope"]]["rule_id"]}
    check(any(required.issubset(path) for path in result["support_sets"]), "incomplete evidence path")
    return result


def record(c, pending, position):
    index = pending["history_id"]
    check(db.history(c)[-1]["id"] == index and db.history(c, index) == pending, "expired task")
    row = pending["decision"]
    book = db.source(c, row["case_id"])
    state, _ = db.knowledge(c)
    check(db.inspect(book, state) == row, "source or knowledge changed")
    fact = dict(binding=binding(book, row), position=position, task_id=index)
    result = decide_once(book, state, row, fact)
    # Only the case report carries this answer. The shared changes ledger stays untouched.
    db.append(c, "reports", dict(report=dict(decision=result, case_only=fact,
                                             question=None, agent=None)))


def recall(c, cid):
    state, _ = db.knowledge(c)
    book = db.source(c, cid)
    row = db.inspect(book, state)
    key = binding(book, row)
    for rec, _ in db.chain(c, "reports"):
        report = rec["report"]
        fact = report.get("case_only")
        if fact and fact["binding"] == key:
            result = decide_once(book, state, row, fact)
            check(result == report["decision"], "case replay mismatch")
            return result
    return row


def present(book, limit):
    print(f'{book["case_id"]} は保留。主寸法に使う位置が未確認です。')
    print(f'原資料 {book["source_id"]}　資料版 {book["source_revision"]}　'
          f'ロット {book["lot_id"]}　ヘッド {book["head"]}')
    print(f'SHA-256 {book["source_sha256"]}')
    print(f'規定 {limit["rule_id"]}　下限 {limit["limit_nm"]} nm（境界を含む）')
    for m in book["measurements"]:
        check(m["status"] == "ok" and m["position"] in POSITIONS and m["notes"], "missing evidence")
        print(f'候補 {POSITIONS[m["position"]]}　{m["cell"]}　{m["value"]} {m["unit"]}')
        for note in m["notes"]:
            print(f'  {note["cell"]} 「{note["quote"]}」')


def dialogue(profile):
    print("合成デモ専用。回答は今回の資料だけに使い、終了時に削除します。")
    print(TASK)
    with db.session(profile) as c:
        db.register(c, ["A01", "A02", "A03"])
        pending = db.answer(c, TASK, "mock")
        trace = pending["agent"]
        check(trace["verified"] and trace["agent_ran"] and trace["tool_calls"] and
              trace["requests"] == trace["connections"] == 0, "mock tool failure")
        print("資料照会済み（Agent.run / mock、実推論 0、通信 0）")
        row = pending["decision"]
        check(row["hold_reason"] == "unconfirmed", "unexpected initial state")
        cid = row["case_id"]
        book = db.source(c, cid)
        state, _ = db.knowledge(c)
        present(book, state["limits"][row["scope"]])

    # The isolated mock has exited. No agent text or CLI argument can supply this answer.
    print("今回の主寸法に使うのはどちらですか？")
    print("「このケースは底部」「このケースは上部」「分からない」から選んでください。")
    try:
        reply = input("回答を1回だけ入力 > ")
    except (KeyboardInterrupt, EOFError):
        reply = ""
    position = choice(reply)
    if position:
        with db.session(profile) as c:
            record(c, pending, position)
        print(f'記憶した内容　{cid} のみ、主寸法は{POSITIONS[position]}。'
              f'{book["lot_id"]}、{book["source_id"]} 資料版 {book["source_revision"]}、'
              '表示したハッシュと現在の規定に限定。別ロットには適用しません。')
    else:
        print("位置を確定できないため、記憶の追加なし。")

    print("同じ依頼を再開します。")
    with db.session(profile) as c:
        check(db.knowledge(c)[0] == state, "knowledge changed")
        result = recall(c, cid)
        if result["numeric"]:
            n = result["numeric"]
            print(f'{cid} {n["result"]} {result["selected_cell"]} {result["measurement_nm"]} nm'
                  f'　下限 {result["limit_nm"]} nm　余裕 {Decimal(n["margin_nm"]):+f} nm')
        else:
            print(f"{cid} UNKNOWN（使用位置が未確認のため保留）")
        for other in ("A02", "A03"):
            control = recall(c, other)
            check(control["hold_reason"] == "unconfirmed", "unexpected transfer")
            print(f'{other}（{db.source(c, other)["lot_id"]}） UNKNOWN（別案件、未確認）')


def main():
    parser = argparse.ArgumentParser(description="合成資料の保留を一度の回答で再開します。")
    parser.parse_args()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error("確認には人が操作する対話端末を使用してください。")
    try:
        with temporary_profile() as profile:
            dialogue(profile)
    except (ValueError, OSError, db.sqlite3.Error) as exc:
        print(f"照合または実行に失敗しました。判断を停止します（{exc}）。", file=sys.stderr)
        return 1
    print("合成デモを終了し、一時DBを削除しました。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
