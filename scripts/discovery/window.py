"""Project selection and document/review controls for Little Agent's existing chat window."""
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .common import Problem
from .materials import ROOT, SUFFIXES, receive
from .present import failure, show_state


def choose_project(directory):
    from scripts.business import database
    root = tk.Tk()
    root.title("Domain Memory")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=24)
    frame.pack()
    ttk.Label(frame, text="どの業務を開きますか", font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
    ttk.Label(frame, text="新しい業務名を入力するか、一覧から選んで再開します。\n資料、規則、発言は業務ごとに保存されます。",
              padding=(0, 10)).pack(anchor="w")
    choices = sorted(p.name for p in directory.iterdir() if (p / "journal.sqlite3").is_file()) if directory.is_dir() else []
    field = ttk.Combobox(frame, values=choices, width=48)
    field.pack(fill="x")
    field.focus_set()
    selection = []

    def select(_event=None):
        name = field.get().strip()
        try:
            database(directory, name)
        except Problem as exc:
            messagebox.showerror("業務名", exc.detail, parent=root)
            return
        selection.append(name)
        root.destroy()

    root.bind("<Return>", select)
    ttk.Button(frame, text="チャットを開く", command=select).pack(anchor="e", pady=(14, 0))
    root.mainloop()
    return selection[0] if selection else None


def window(root, worker, name):
    from little_agent.gui import ChatWindow
    from .host import NOTICE

    class BusinessWindow(ChatWindow):
        def __init__(self):
            self.controls = []
            super().__init__(root, worker, [name])
            root.title("Domain Memory — " + name)
            root.minsize(900, 600)
            self.read_only_box.pack_forget()
            self.agent_box.grid_remove()
            self.add_button.configure(text="資料を追加", command=self.pick)
            self.clear_button.configure(text="表示をクリア")
            for label, handler in (("学習を依頼", lambda: self.submit("/learn")),
                                   ("現在の業務", lambda: self.submit("/state")),
                                   ("候補を確認", lambda: self.submit("/review")),
                                   ("別の例で検査", self.probe),
                                   ("確認した版を採用", self.adopt)):
                button = ttk.Button(self.add_button.master, text=label, command=handler, state="disabled")
                button.pack(side="left", padx=(6, 0))
                self.controls.append(button)

        def _set_busy(self, busy):
            super()._set_busy(busy)
            for button in self.controls:
                button.configure(state="disabled" if busy or self.closing or self.finished else "normal")
            if self.controls and not busy and not (self.context and self.context.session.last_review):
                for button in self.controls[-2:]:
                    button.configure(state="disabled")

        def _update_details(self, ctx):
            self.context = ctx
            self.details.configure(text=f"業務　{name}　｜　{NOTICE}")

        def append(self, role, message):
            if role == "system" and "/add_directory" in message:
                super().append("system", "「資料を追加」→「学習を依頼」で開始します。下の欄に直接説明もできます。"
                                          "不明点に答えたら、候補の根拠と試験を確認してください。")
                super().append("system", show_state(self.context.session.domain.inspect()))
                return
            super().append(role, message)

        def pick(self):
            if self.busy or self.closing or not self.context:
                return
            paths = filedialog.askopenfilenames(parent=root, title="この業務で使う資料を選択",
                        filetypes=[("対応資料", " ".join("*" + s for s in SUFFIXES))],
                        initialdir=str(ROOT / "examples/discovery"))
            if not paths:
                return
            try:
                session = self.context.session
                materials = receive(session.domain, paths)
                session.last_review = None
                self._set_busy(False)
                self.append("system", "手元に登録しました。まだ送信していません。\n" +
                            "\n".join(key + "　" + title for title, key in materials) +
                            "\n「学習を依頼」またはチャット欄で目的を伝えてください。")
            except Problem as exc:
                self.append("error", failure(exc.report()))
            except (OSError, sqlite3.Error) as exc:
                self.append("error", str(exc))

        def probe(self):
            if self.busy or self.closing or not self.context:
                return
            from .example_form import ExampleForm
            session = self.context.session
            if session.last_review:
                try:
                    def recorded(info):
                        session.last_review = (info["version"], info["token"]) if info["current"] else None
                        ready = info["current"] and info["independent"]["ready"]
                        self.append("system", "手元の検査を保存しました。" +
                                    ("確認した版を採用できます。" if ready else "候補の確認を続けてください。"))
                        self._set_busy(False)
                    return ExampleForm(root, session.domain, *session.last_review, on_record=recorded)
                except Problem as exc:
                    self.append("error", failure(exc.report()))

        def adopt(self):
            if self.busy or self.closing or not self.context:
                return
            review = self.context.session.last_review
            if review and messagebox.askyesno("手元の試算に採用",
                    f"業務「{name}」の候補 {review[0]} の根拠、適用範囲、例外と試験を確認しましたか？\n"
                    "以後この業務で使う版を変更します。これまでの結果は残ります。",
                    parent=root, default=messagebox.NO):
                self.submit("/adopt " + " ".join(review))

    return BusinessWindow()


def launch(host):
    from little_agent.gui import ChatWorker
    root = tk.Tk()
    worker = ChatWorker(host.create, host.stop, host.close)
    window(root, worker, host.name)
    root.mainloop()
    return 0
