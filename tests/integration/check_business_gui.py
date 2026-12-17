"""Hidden Tk smoke test. File picker and confirmation are local fakes; no API calls."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch

from little_agent.gui import ChatWorker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.discovery.demo import install, response, story
from scripts.discovery.domain import Domain
from scripts.discovery.example_form import ExampleForm
from scripts.discovery.common import encode
from scripts.discovery.host import Host
from scripts.discovery.window import window


def buttons(parent, label):
    for widget in parent.winfo_children():
        if widget.winfo_class() == "TButton" and widget.cget("text") == label:
            yield widget
        yield from buttons(widget, label)


def verify_all(root, tmp):
    domain = Domain(Path(tmp) / "two.sqlite3")
    note = "提出済みは1、未提出は0。"
    source = domain.source("合成", note)["id"]
    candidate = domain.propose_model(
        base="new", answers=[], reason="提出を集計",
        model={"purpose": "提出済みの件数", "scope": "各人",
               "inputs": [dict(name="sent", type="boolean", meaning="提出済み")],
               "rules": [dict(id="r", claim=note, citations=[dict(source=source, quote=note)])],
               "sql": "SELECT sent AS result, 'r' AS basis FROM job"},
        tests=[dict(id=f"t{i}", input=dict(sent=bool(i)), expect=dict(result=i, basis="r")) for i in (0, 1)])
    form = ExampleForm(root, domain, candidate["id"], domain.review()["token"])
    for index, value in enumerate(("false", "true")):
        assert form.job["sent"][0].get() == value and not form.expected.get()
        form.expected.insert(0, str(index))
        form.check()
        assert f"残り {1-index} 通り" in form.message.get(), form.message.get()
        assert domain.review()["independent"]["ready"] == bool(index)
    form.window.destroy()


class Offline:
    def __init__(self):
        self.queue = [response(t["replies"][0]) for t in story()["turns"][:2]]

    def complete(self, model, messages, tools):
        assert model == "replay" and not tools.names()
        return {"content": self.queue.pop(0)}


def check(tmp):
    host = Host(tmp, "合成の教室", sys.executable, Offline())
    worker = ChatWorker(host.create, host.stop, host.close)
    root = tk.Tk()
    root.withdraw()
    chat = window(root, worker, host.name)
    done, errors = [], []
    root.report_callback_exception = lambda typ, value, tb: (errors.append(value), root.quit())

    def drive(stage=0):
        if chat.finished:
            raise RuntimeError(chat.transcript.get("1.0", "end"))
        if chat.busy:
            root.after(30, drive, stage)
            return
        transcript = chat.transcript.get("1.0", "end")
        if stage == 0:
            assert "資料を追加" in transcript and "/add_directory" not in transcript
            with patch("tkinter.filedialog.askopenfilenames", return_value=[ROOT / "examples/discovery/folio-1.md"]):
                chat.add_button.invoke()
            assert "s1" in chat.transcript.get("1.0", "end")
            before = host.domain.history()["head"]
            chat.input.insert("1.0", "未送信の下書き")
            panel = chat.preview()
            assert "未送信の下書き" in panel.get("1.0", "end")
            assert "example.invalid" in panel.get("1.0", "end")
            assert before == host.domain.history()["head"]
            next(buttons(root, "入力欄に戻る")).invoke()
            assert chat.input.get("1.0", "end-1c") == "未送信の下書き"
            chat.input.delete("1.0", "end")
            chat.controls[0].invoke()
        elif stage == 1:
            assert "確認したい点" in transcript, transcript
            chat.input.insert("1.0", story()["turns"][1]["request"])
            chat.send_button.invoke()
        elif stage == 2:
            assert "候補 p4" in transcript
            assert chat.controls[-1].instate(["disabled"])
            chat.controls[2].invoke()
        elif stage == 3:
            assert "実行する SQL" in transcript
            assert chat.controls[-1].instate(["disabled"])
            prior = host.domain.history()["head"]
            form = chat.probe()
            next(buttons(form.window, "未検査の入力例を使う")).invoke()
            assert "正解を入力" in form.message.get() and form.expected.get() == ""
            shown = form.user_input()
            form.expected.insert(0, "12")
            form.suggest()
            assert form.expected.get() == "12" and form.user_input() == shown
            assert not host.domain.review()["independent"]["results"]
            form.window.destroy()
            form = chat.probe()
            for field, value in dict(attendance="5", shelf="4", tags="1").items():
                form.job[field][0].insert(0, value)
            form.expected.insert(0, "0")
            form.check()
            assert form.message.get().startswith("不一致")
            assert not host.domain.review()["independent"]["ready"]
            form.window.destroy()
            host.domain.retire_example("v1", "合成誤記を訂正")
            chat.context.session.last_review = ("p4", host.domain.review()["token"])
            form = chat.probe()
            for field, value in dict(attendance="5", shelf="4", tags="1").items():
                form.job[field][0].insert(0, value)
            form.expected.delete(0, "end")
            form.expected.insert(0, "1")
            form.check()
            assert form.message.get().startswith("一致")
            assert not chat.controls[-1].instate(["disabled"])
            form.window.destroy()
            assert host.domain.history()["head"] == prior
            other = Domain(Path(tmp) / "extra.sqlite3")
            install(other, story("proof"))
            turn = story("proof")["turns"][0]
            other.source("対話", turn["request"], "user")
            other.propose_model(**turn["replies"][0]["action"]["arguments"])
            form = ExampleForm(root, other, "p4", other.review()["token"])
            form.hold.set(True)
            form.check()
            assert "保留" in form.message.get()
            form.hold.set(False)
            form.empty.set(True)
            form.expected.insert(0, "原稿待ち")
            form.check()
            assert "候補の試験と同じ" in form.message.get()
            form.expected.delete(0, "end")
            form.expected.insert(0, "印刷へ")
            for seq, action in [("4", "確認"), ("2", "差替")]:
                form.detail["seq_no"][0].insert(0, seq)
                form.detail["record"][0].set(action)
                form.add()
            form.check()
            assert "印刷へ" in form.message.get()
            form.window.destroy()
            verify_all(root, tmp)
            with patch("tkinter.messagebox.askyesno", return_value=False):
                chat.controls[-1].invoke()
            assert not host.domain.inspect()["active"]
            with patch("tkinter.messagebox.askyesno", return_value=True):
                chat.controls[-1].invoke()
        elif stage == 4:
            assert "手元の試算に採用しました" in transcript, transcript
            assert host.domain.inspect()["active"]["id"] == "p4"
            chat.controls[1].invoke()
        elif stage == 5:
            assert "規則と出典" in transcript
            sheet = host.domain.source("合成.csv", "票,出席,棚,札\nA,4,2,0")
            chat.shortcuts["表から試算"].invoke()
            sheet_form = chat.table_dialog
            assert sheet_form.info["source"] == sheet["id"]
            assert not sheet_form.can_repeat()
            sheet_form.fields["key", ""].set("票")
            for field, label in (("attendance", "出席"), ("shelf", "札"), ("tags", "棚")):
                sheet_form.fields["columns", field].set(label)
            sheet_form.preview()
            next(buttons(root, "戻って修正")).invoke()
            assert not host.domain.inspect().get("last_batch")
            sheet_form = chat.table_dialog
            assert sheet_form.fields["columns", "shelf"].get() == "札"
            sheet_form.fields["columns", "shelf"].set("棚")
            sheet_form.fields["columns", "tags"].set("札")
            sheet_form.preview()
            next(buttons(root, "対応を確認して試算")).invoke()
        elif stage == 6:
            assert "表の試算" in transcript
            assert host.domain.inspect()["last_batch"]["cases"][0]["output"]["result"] == 1
            host.domain.source("翌日.csv", "票,出席,棚,札\nB,14,4,1")
            dialog = chat.table()
            assert dialog.can_repeat()
            dialog.header.set("2")
            assert not dialog.can_repeat()
            dialog.header.set("1")
            dialog.calculate()
        elif stage == 7:
            assert host.domain.inspect()["last_batch"]["cases"][0]["key"] == "B"
            chat.shortcuts["変更の影響"].invoke()
        elif stage == 8:
            assert "最初の版です" in transcript
            dialog = chat.flag()
            assert dialog.rows[0]["case_id"] == "B"
            assert "案件番号　B" in dialog.details.get("1.0", "end")
            dialog.record()
            assert not host.domain.inspect()["issues"]
            dialog.note.insert(0, "控えと違う。原因は未確認。")
            dialog.record()
            assert host.domain.inspect()["issues"][0]["case_id"] == "B"
            assert "まだ送信していません" in chat.transcript.get("1.0", "end")
            with patch("scripts.discovery.window.choose_project", return_value="別の合成業務"):
                chat.shortcuts["業務を選ぶ"].invoke()
        elif stage == 9:
            assert chat.name == "別の合成業務" and "表の試算" not in transcript
            assert not host.domain.inspect()["sources"] and not chat.context.session.last_review
            host.domain.source("受領", "受付個数の3倍の点数。受付個数を担当者に確認してください。")
            host.provider.queue.append(encode(dict(purpose="得点", result="integer", table="job",
                                                   fields=[dict(label="申込数", type="integer", min=0)])))
            editor = chat.draft()
            editor.note.set("申込数を使わず、受付個数を使う。")
            editor.record()
            assert "記録しました" in editor.status.get()
            editor.ask()
        elif stage == 10:
            assert "業務の項目案" in transcript
            editor = chat.draft()
            assert editor.goal.get() == "得点" and editor.rows[1][0].get() == "申込数"
            editor.rows[1][0].delete(0, "end")
            editor.rows[1][0].insert(0, "受付個数")
            editor.add()
            editor.remove(2)
            editor.compose(True)
            next(buttons(root, "入力欄に戻る")).invoke()
            assert chat.context.session.outline[0]["fields"][0]["label"] == "受付個数"
            host.provider.queue.extend([encode(dict(scope="受付済み", expression="col1 * 3", claim="3倍")),
                                        encode({"examples": [dict(input={"col1": i}, result=i*3)
                                                              for i in (1, 2, 4)]})])
            editor.create.invoke()
        elif stage == 11:
            assert "自己検査を通過" in transcript, transcript
            assert not host.domain.inspect()["active"]
            chat.submit("/switch 合成の教室")
        else:
            assert chat.name == "合成の教室" and "採用版 p4" in transcript
            assert not host.provider.queue
            done.append(True)
            chat.close()
            return
        root.after(30, drive, stage + 1)

    root.after(100, drive)
    root.after(60000, root.quit)
    try:
        root.mainloop()
    finally:
        worker.close()
        worker.thread.join(timeout=3)
    if errors:
        raise errors[0]
    assert done and not worker.thread.is_alive()
    print("GUI OK　資料追加 → 質問 → 回答 → 別例・明細検査 → 採用 → 列確認 → 試算 → 影響 → 業務切替（合成再生）")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as base:
        check(base)
