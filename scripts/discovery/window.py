"""Project selection and document/review controls for Little Agent's existing chat window."""
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .common import Problem
from .catalog import catalog, project_path
from .materials import ROOT, SUFFIXES, receive
from .present import failure, show_state


def choose_project(directory, parent=None):
    root = tk.Toplevel(parent) if parent else tk.Tk()
    root.title("Domain Memory — 業務を選ぶ")
    root.minsize(650, 420)
    if parent:
        root.transient(parent)
        root.grab_set()
    frame = ttk.Frame(root, padding=22)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="どの業務を開きますか", font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
    ttk.Label(frame, text="依頼の言葉から端末内の候補を探せます。選ぶまで資料や会話は移りません。",
              padding=(0, 10)).pack(anchor="w")
    searchbar = ttk.Frame(frame)
    searchbar.pack(fill="x")
    query = ttk.Entry(searchbar)
    query.pack(side="left", fill="x", expand=True)
    hint = tk.StringVar(root)
    ttk.Label(frame, textvariable=hint, padding=(0, 8)).pack(anchor="w")
    items = ttk.Treeview(frame, columns=("name", "version", "purpose"), show="headings",
                         height=7, selectmode="browse")
    for key, title, width in (("name", "業務名", 145), ("version", "採用版", 85), ("purpose", "目的", 405)):
        items.column(key, width=width, stretch=key == "purpose")
        items.heading(key, text=title, anchor="w")
    box = ttk.Frame(frame)
    box.pack(side="bottom", fill="x", pady=(14, 0))
    ttk.Label(box, text="業務名（新規作成も可）").pack(side="left")
    field = ttk.Entry(box, width=28)
    field.pack(side="left", padx=8, fill="x", expand=True)
    scroll = ttk.Scrollbar(frame, command=items.yview)
    scroll.pack(side="right", fill="y")
    items.configure(yscrollcommand=scroll.set)
    items.pack(fill="both", expand=True)
    selection = []

    def search(_event=None):
        items.delete(*items.get_children())
        field.delete(0, "end")
        try:
            result = catalog(directory, query.get())
        except (Problem, OSError) as exc:
            hint.set(str(exc))
            return "break"
        for item in result["projects"]:
            version = item["version"] or "未採用"
            if item["version"] and item["paused"]:
                version += " 要確認"
            items.insert("", "end", iid=item["name"], values=(item["name"], version, item["purpose"]))
        suggestion = result["suggestion"]
        if suggestion:
            hint.set("依頼に近い業務　" + suggestion + "　目的を確かめて開いてください。")
            items.selection_set(suggestion)
        else:
            hint.set("一覧から選ぶか、下の欄に新しい業務名を入力してください。")
        return "break"

    def pick(_event=None):
        if items.selection():
            field.delete(0, "end")
            field.insert(0, items.selection()[0])

    def select(_event=None):
        name = field.get().strip()
        try:
            project_path(directory, name)
        except Problem as exc:
            messagebox.showerror("業務名", exc.detail, parent=root)
            return
        selection.append(name)
        root.destroy()

    ttk.Button(searchbar, text="目的から探す", command=search).pack(side="right", padx=(8, 0))
    ttk.Button(box, text="チャットを開く", command=select).pack(side="right")
    query.bind("<Return>", search)
    items.bind("<<TreeviewSelect>>", pick)
    items.bind("<Double-1>", select)
    field.bind("<Return>", select)
    root.bind("<Escape>", lambda _: root.destroy())
    search()
    field.focus_set()
    if parent:
        parent.wait_window(root)
    else:
        root.mainloop()
    return selection[0] if selection else None


def window(root, worker, name):
    from little_agent.gui import ChatWindow
    from .host import LOCAL_NOTICE, NOTICE, outgoing

    class BusinessWindow(ChatWindow):
        def __init__(self):
            self.controls = []
            self.shortcuts = {}
            self.name = name
            super().__init__(root, worker, [name])
            root.title("Domain Memory — " + name)
            root.minsize(900, 600)
            self.read_only_box.pack_forget()
            self.agent_box.grid_remove()
            extra = ttk.Frame(self.agent_box.master)
            extra.grid(row=0, column=1, columnspan=2, sticky="e")
            for label, handler in (("業務を選ぶ", self.switch), ("変更の影響", lambda: self.submit("/impact")),
                                   ("列の確認", self.mapping), ("表から試算", self.table),
                                   ("結果を指摘", self.flag), ("項目から作る", self.draft),
                                   ("送信内容", self.preview)):
                button = ttk.Button(extra, text=label, command=handler, state="disabled")
                button.pack(side="left", padx=(8, 0))
                self.shortcuts[label] = button
            self.add_button.configure(text="資料を追加", command=self.pick)
            self.clear_button.configure(text="表示をクリア")
            for label, handler in (("学習を依頼", lambda: self.submit("/learn")),
                                   ("業務モデル", lambda: self.submit("/model")),
                                   ("候補を確認", lambda: self.submit("/review")),
                                   ("別の例で検査", self.probe),
                                   ("確認した版を採用", self.adopt)):
                button = ttk.Button(self.add_button.master, text=label, command=handler, state="disabled")
                button.pack(side="left", padx=(6, 0))
                self.controls.append(button)

        def _set_busy(self, busy):
            super()._set_busy(busy)
            for button in [*self.controls, *self.shortcuts.values()]:
                button.configure(state="disabled" if busy or self.closing or self.finished else "normal")
            if self.controls and not busy and not (self.context and self.context.session.last_review):
                for button in self.controls[-2:]:
                    button.configure(state="disabled")
            if self.controls and self.context and self.context.agent.llm.provider is None:
                self.controls[0].configure(state="disabled")
            if self.controls and self.context and not self.context.session.can_adopt:
                self.controls[-1].configure(state="disabled")

        def _update_details(self, ctx):
            self.context = ctx
            if self.name != ctx.active_agent:
                self.name = ctx.active_agent
                root.title("Domain Memory — " + self.name)
                self.transcript.configure(state="normal")
                self.transcript.delete("1.0", "end")
                self.transcript.configure(state="disabled")
                self.input.delete("1.0", "end")
                self.input.edit_reset()
                self.append("system", f"業務　{self.name}\n" + show_state(ctx.session.domain.inspect()))
            notice = LOCAL_NOTICE if ctx.agent.llm.provider is None else NOTICE
            self.details.configure(text=f"業務　{self.name}　｜　{notice}")

        def switch(self):
            if self.input.get("1.0", "end-1c").strip():
                self.append("system", "切り替える前に入力欄の下書きを保存するか、欄を空にしてください。")
                return
            choice = choose_project(self.context.session.domain.journal.path.parent.parent, root)
            if choice:
                self.submit("/switch " + choice)

        def mapping(self, key=None):
            from .present import mapping_text
            session = self.context.session
            try:
                info = session.domain.review_mapping(key)
            except Problem as exc:
                self.append("error", failure(exc.report()))
                return
            win = tk.Toplevel(root)
            win.title("列の対応を確認 — " + self.name)
            win.transient(root)
            win.grab_set()
            from tkinter.scrolledtext import ScrolledText
            panel = ScrolledText(win, width=82, height=20, padx=14, pady=14, wrap="word", font="TkTextFont")
            panel.insert("1.0", mapping_text(info).rsplit("\n", 1)[0])
            panel.configure(state="disabled")
            panel.pack(fill="both", expand=True)

            def accept():
                session.last_mapping = (info["id"], info["token"])
                win.destroy()
                self.submit("/confirm " + " ".join(session.last_mapping))

            actions = ttk.Frame(win, padding=12)
            actions.pack(fill="x")
            def adjust():
                win.destroy()
                self.table(info["binding"])
            ttk.Button(actions, text="閉じる", command=win.destroy).pack(side="left")
            ttk.Button(actions, text="戻って修正", command=adjust).pack(side="left", padx=8)
            ttk.Button(actions, text="対応を確認して試算", command=accept).pack(side="right")
            win.bind("<Escape>", lambda _: win.destroy())

        def flag(self):
            from .issue_form import IssueForm
            from .present import summary
            session = self.context.session
            def recorded(result):
                session.last_review = None
                session.can_adopt = False
                self._set_busy(False)
                self.append("system", summary("report_error", result) +
                            "\n手元に記録しました。まだ送信していません。追加の根拠を確認してください。")
            try:
                return IssueForm(root, session.domain, recorded)
            except Problem as exc:
                self.append("error", failure(exc.report()))
            except (OSError, sqlite3.Error) as exc:
                self.append("error", str(exc))

        def draft(self):
            from .outline_form import OutlineForm
            try:
                return OutlineForm(root, self.context.session, self.submit, self.preview)
            except Problem as exc:
                self.append("error", failure(exc.report()))
            except (OSError, sqlite3.Error) as exc:
                self.append("error", str(exc))

        def preview(self, command=None, parent=None):
            from tkinter.scrolledtext import ScrolledText
            try:
                draft = command if command else self.input.get("1.0", "end-1c")
                content = outgoing(self.context.session, draft)
            except Problem as exc:
                self.append("error", failure(exc.report()))
                return
            except (OSError, sqlite3.Error) as exc:
                self.append("error", str(exc))
                return
            win = tk.Toplevel(parent or root)
            win.title("送信内容 — " + self.name)
            win.transient(parent or root)
            panel = ScrolledText(win, width=84, height=28, padx=16, pady=12, wrap="word", font="TkTextFont")
            panel.insert("1.0", content)
            panel.configure(state="disabled")
            panel.pack(fill="both", expand=True)
            def back():
                win.destroy()
                if parent and parent.winfo_exists():
                    parent.grab_set()
            ttk.Button(win, text="入力欄に戻る", command=back).pack(pady=10)
            win.bind("<Escape>", lambda _: back())
            win.protocol("WM_DELETE_WINDOW", back)
            win.grab_set()
            return panel

        def table(self, previous=None):
            from .table_form import TableForm
            session = self.context.session
            try:
                self.table_dialog = TableForm(root, session.domain, self.mapping, self.submit,
                                              previous, session.agent.llm.provider is not None)
                return self.table_dialog
            except Problem as exc:
                self.append("error", failure(exc.report()))
            except (OSError, sqlite3.Error) as exc:
                self.append("error", str(exc))

        def append(self, role, message):
            if role == "system" and "/add_directory" in message:
                if self.context.agent.llm.provider is None:
                    super().append("system", "「業務モデル」で手元の規則を確認できます。"
                                             "新しい表を追加したら「表から試算」で列を選べます。")
                else:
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
                session.can_adopt = False
                self._set_busy(False)
                advice = ("「表から試算」で列の対応を選べます。" if session.agent.llm.provider is None
                          else "「学習を依頼」またはチャット欄で目的を伝えてください。採用済みなら「表から試算」も使えます。")
                self.append("system", "手元に登録しました。まだ送信していません。\n" +
                            "\n".join(key + "　" + title for title, key in materials) +
                            "\n" + advice)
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
                        session.can_adopt = ready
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
                    f"業務「{self.name}」の候補 {review[0]} の根拠、適用範囲、例外と試験を確認しましたか？\n"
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
