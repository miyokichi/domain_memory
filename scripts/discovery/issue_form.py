"""Point out a problem with one local decision without invoking a provider."""
import sqlite3
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from .common import Problem, encode, require
from .domain import ISSUE_CATEGORIES
from .present import REASONS, failure


class IssueForm:
    def __init__(self, parent, domain, recorded):
        self.domain, self.recorded = domain, recorded
        self.rows = domain.recent_runs()
        require(self.rows, "no_result_to_dispute")
        win = self.window = tk.Toplevel(parent)
        win.transient(parent)
        win.title("試算結果への指摘")
        win.minsize(640, 480)
        win.grab_set()
        win.bind("<Escape>", lambda _: win.destroy())
        frame = ttk.Frame(win, padding=18)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(2, weight=1)
        ttk.Label(frame, text="今の採用版の試算から1件を選びます。直近100件まで表示します。").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        ttk.Label(frame, text="試算と案件番号").grid(row=1, column=0, sticky="w")
        labels = []
        for row in self.rows:
            output = row["output"]
            outcome = output["result"] if output["result"] is not None else "保留"
            labels.append(f"{row['id']}　{row.get('case_id', '番号なし')}　{outcome}"[:110])
        self.choice = ttk.Combobox(frame, values=labels, state="readonly", width=52)
        self.choice.grid(row=1, column=1, sticky="ew", padx=(10, 0))
        self.choice.bind("<<ComboboxSelected>>", self.show)
        self.choice.current(0)
        self.details = ScrolledText(frame, wrap="word", font="TkTextFont", height=8, width=70, padx=10, pady=10)
        self.details.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=12)
        self.show()
        ttk.Label(frame, text="考えられる原因").grid(row=3, column=0, sticky="w")
        self.category = ttk.Combobox(frame, state="readonly", values=[s[0] for s in ISSUE_CATEGORIES.values()])
        self.category.grid(row=3, column=1, sticky="ew", padx=(10, 0))
        self.category.current(0)
        ttk.Label(frame, text="何が違いましたか").grid(row=4, column=0, sticky="w")
        self.note = ttk.Entry(frame)
        self.note.grid(row=4, column=1, sticky="ew", pady=12, padx=(10, 0))
        self.message = tk.StringVar(win, "指摘した案件を保留します。案件番号がないと同じ入力の試算も保留します。"
                                   "改訂の疑いがあれば他の案件も確認待ちになります。\n"
                                   "記録時は送信しません。後で学習を依頼すると、指摘と原票も送信対象になります。")
        ttk.Label(frame, textvariable=self.message, wraplength=580).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(0, 14))
        ttk.Button(frame, text="閉じる", command=win.destroy).grid(row=6, column=0, sticky="w")
        ttk.Button(frame, text="指摘を手元に記録", command=self.record).grid(row=6, column=1, sticky="e")
        self.note.focus_set()

    def show(self, _event=None):
        row = self.rows[self.choice.current()]
        out = row["output"]
        detail = f"採用版 {row['version']}　原票 {row.get('source') or '手入力'}　実行 {row['id']}"
        result = out["result"]
        if result is None:
            result = "保留　" + REASONS.get(out["reason"], out["reason"]) + "　" + out.get("field", "")
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", f"{detail}\n案件番号　{row.get('case_id', 'なし')}\n"
                            f"試算　{result}\n入力　{encode(row['inputs'])}")
        self.details.configure(state="disabled")

    def record(self):
        note = self.note.get().strip()
        if not note:
            self.message.set("原票との違いや、現場で分かったことを記入してください。")
            return
        row = self.rows[self.choice.current()]
        category = list(ISSUE_CATEGORIES)[self.category.current()]
        try:
            result = self.domain.flag(row["id"], category, note)
        except Problem as exc:
            self.message.set(failure(exc.report()))
            return
        except (OSError, sqlite3.Error):
            self.message.set("記録できませんでした。保存先を確認してください。")
            return
        self.window.destroy()
        self.recorded(result)
