"""An optional local example check in Little Agent's existing review flow."""
from decimal import Decimal, InvalidOperation
import sqlite3
import tkinter as tk
from tkinter import ttk

from .common import Problem, encode, require
from .present import REASONS, failure
from .tables import _type


class ExampleForm:
    def __init__(self, parent, domain, version, token):
        self.domain, self.version, self.token = domain, version, token
        draft = domain.review(version)
        require(draft["current"] and draft["token"] == token, "stale_candidate")
        require(draft["report"]["passed"], "failed_checks")
        model = draft["arguments"]["model"]
        self.rows = []
        win = self.window = tk.Toplevel(parent)
        win.title("別の例で検査 — " + version)
        win.transient(parent)
        win.geometry("760x610")
        win.minsize(570, 400)
        win.columnconfigure(0, weight=1)
        win.rowconfigure(1, weight=1)
        ttk.Label(win, padding=(16, 12), wraplength=660,
                  text=f"未採用の候補 {version} を手元で検査します。入力と結果は保存・送信しません。\n"
                       + model["purpose"]).grid(row=0, column=0, sticky="ew")
        panel = tk.Canvas(win, highlightthickness=0)
        bar = ttk.Scrollbar(win, orient="vertical", command=panel.yview)
        panel.configure(yscrollcommand=bar.set)
        panel.grid(row=1, column=0, sticky="nsew", padx=(16, 0))
        bar.grid(row=1, column=1, sticky="ns")
        form = ttk.Frame(panel, padding=10)
        frame_id = panel.create_window(0, 0, window=form, anchor="nw")
        form.bind("<Configure>", lambda _: panel.configure(scrollregion=panel.bbox("all")))
        panel.bind("<Configure>", lambda event: panel.itemconfigure(frame_id, width=event.width))
        self.job = self.fields(form, model["inputs"])
        self.detail = {}
        if model.get("items"):
            ttk.Label(form, text="明細を1行ずつ追加").pack(anchor="w", pady=(12, 4))
            self.detail = self.fields(form, model["items"])
            actions = ttk.Frame(form)
            actions.pack(fill="x", pady=4)
            ttk.Button(actions, text="この明細を追加", command=self.add).pack(side="left")
            ttk.Button(actions, text="選択行を削除", command=self.remove).pack(side="left", padx=6)
            self.empty = tk.BooleanVar(win, False)
            ttk.Checkbutton(actions, text="明細0件を確認", variable=self.empty).pack(side="left")
            self.entries = tk.Listbox(form, height=4, exportselection=False)
            self.entries.pack(fill="x")
        footer = ttk.Frame(win, padding=16)
        footer.grid(row=2, column=0, sticky="ew")
        footer.columnconfigure(1, weight=1)
        ttk.Label(footer, text="手元の正解（任意）").grid(row=0, column=0, sticky="w")
        self.expected = ttk.Entry(footer)
        self.expected.grid(row=0, column=1, sticky="ew", padx=8)
        self.hold = tk.BooleanVar(win, False)
        ttk.Checkbutton(footer, text="保留が正解", variable=self.hold).grid(row=0, column=2)
        self.message = tk.StringVar(win, "空欄は未入力として扱います。")
        ttk.Label(footer, textvariable=self.message, wraplength=600,
                  padding=(0, 10)).grid(row=1, column=0, columnspan=3, sticky="w")
        ttk.Button(footer, text="検査する", command=self.check).grid(row=2, column=0, sticky="w")
        ttk.Button(footer, text="閉じる", command=win.destroy).grid(row=2, column=2, sticky="e")
        win.bind("<Escape>", lambda _: win.destroy())
        win.grab_set()

    @staticmethod
    def fields(form, specs):
        widgets = {}
        for spec in specs:
            row = ttk.Frame(form)
            row.pack(fill="x", pady=3)
            choices = spec.get("choices")
            if spec["type"] == "boolean":
                choices = ["true", "false"]
            if choices:
                entry = ttk.Combobox(row, values=["", *map(str, choices)], state="readonly", width=18)
            else:
                entry = ttk.Entry(row, width=20)
            entry.pack(side="right")
            name = spec["name"]
            hint = {"integer": "整数", "text": "文字", "date": "YYYY-MM-DD",
                    "boolean": "真偽", "number": "数値"}[spec["type"]]
            if spec.get("unit"):
                hint += "・" + spec["unit"]
            ttk.Label(row, text=f"{spec['meaning']}（{hint}）  {name}",
                      wraplength=350).pack(side="left", fill="x", expand=True)
            widgets[name] = (entry, spec)
        return widgets

    @staticmethod
    def values(fields):
        return {k: _type(spec, entry.get().strip()) for k, (entry, spec) in fields.items()}

    def add(self):
        if len(self.rows) >= 200:
            self.message.set("明細は200行までです。")
            return
        self.empty.set(False)
        row = self.values(self.detail)
        self.rows.append(row)
        self.entries.insert("end", encode(row))
        self.entries.see("end")
        for entry, _ in self.detail.values():
            if isinstance(entry, ttk.Combobox):
                entry.set("")
            else:
                entry.delete(0, "end")
        self.message.set(f"明細 {len(self.rows)}行を検査します。")

    def remove(self):
        for index in reversed(self.entries.curselection()):
            self.entries.delete(index)
            self.rows.pop(index)
        self.message.set(f"明細 {len(self.rows)}行を検査します。")

    def check(self):
        inputs = self.values(self.job)
        if self.detail:
            if any(entry.get().strip() for entry, _ in self.detail.values()):
                self.message.set("編集中の明細を追加するか、欄を空にしてください。")
                return
            if self.rows and self.empty.get():
                self.message.set("明細の行があるため0件として扱えません。")
                return
            if self.rows or self.empty.get():
                inputs["items"] = self.rows
        expected = self.expected.get().strip()
        if expected and self.hold.get():
            self.message.set("正解の値を消すか「保留が正解」を外してください。")
            return
        try:
            output = self.domain.check_example(self.version, self.token, inputs)
        except Problem as exc:
            self.message.set(failure(exc.report()))
            return
        except (OSError, sqlite3.Error):
            self.message.set("業務の保存先を確認してください。")
            return
        actual = output["result"]
        reason = output.get("reason", "")
        result = (f"保留　{REASONS.get(reason, reason)} {output.get('field', '')}" if actual is None else
                  f"結果　{actual}　根拠 {output.get('basis', '')}")
        if expected or self.hold.get():
            if self.hold.get():
                match = actual is None
            elif type(actual) in (int, float):
                try:
                    match = Decimal(str(actual)) == Decimal(expected)
                except InvalidOperation:
                    match = False
            else:
                match = actual == expected
            result = ("一致" if match else "不一致　採用前に確認してください") + "\n" + result
        self.message.set(result)
