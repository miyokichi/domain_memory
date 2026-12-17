"""Hidden Tk smoke test. File picker and confirmation are local fakes; no API calls."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch

from little_agent.gui import ChatWorker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.discovery.demo import response, story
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
    print("GUI OK　資料追加 → 質問 → 回答 → 確認 → キャンセル → 採用 → 終了（合成再生）")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as base:
        check(base)
