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
from scripts.discovery.host import Host
from scripts.discovery.window import window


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
            prior = host.domain.history()["head"]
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
            with patch("tkinter.messagebox.askyesno", return_value=False):
                chat.controls[-1].invoke()
            assert not host.domain.inspect()["active"]
            with patch("tkinter.messagebox.askyesno", return_value=True):
                chat.controls[-1].invoke()
        else:
            assert "手元の試算に採用しました" in transcript, transcript
            assert host.domain.inspect()["active"]["id"] == "p4"
            done.append(True)
            chat.close()
            return
        root.after(30, drive, stage + 1)

    root.after(100, drive)
    root.after(15000, root.quit)
    try:
        root.mainloop()
    finally:
        worker.close()
        worker.thread.join(timeout=3)
    if errors:
        raise errors[0]
    assert done and not worker.thread.is_alive()
    print("GUI OK　資料追加 → 質問 → 回答 → 確認 → 別例・明細検査 → キャンセル → 採用 → 終了（合成再生）")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as base:
        check(base)
