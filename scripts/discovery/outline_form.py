"""Local editor for a first model's columns. No scripts or SQL required from the user."""
import csv
from io import StringIO
import sqlite3
import tkinter as tk
from tkinter import ttk

from . import composition
from .common import Problem, decode, encode, require
from .grounding import confirmation_requests
from .present import failure

TYPES = {"整数": "integer", "数値": "number", "区分・文字": "text", "日付": "date", "真偽": "boolean"}
NAMES = {v: k for k, v in TYPES.items()}
TABLES = {"1件ずつ": "job", "同じ案件の複数行を集計": "items"}


def options_text(items):
    out = StringIO()
    csv.writer(out).writerow(encode(v) if type(v) is bool else v for v in items)
    return out.getvalue().rstrip("\r\n")


class OutlineForm:
    def __init__(self, parent, session, submit, preview):
        self.session, self.submit, self.preview = session, submit, preview
        state = session.domain.inspect(for_learner=True)
        require(not state["active"], "first_draft_only")
        self.key = composition.stamp(state)
        plan, stamp = session.outline or ({}, self.key)
        if stamp != self.key:
            plan = {}
        win = self.window = tk.Toplevel(parent)
        win.title("入力項目から候補を作る")
        win.transient(parent)
        win.geometry("880x580")
        win.minsize(770, 500)
        win.columnconfigure(0, weight=1)
        win.rowconfigure(2, weight=1)
        win.bind("<Escape>", lambda _: win.destroy())
        header = ttk.Frame(win, padding=(18, 14, 18, 4))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text="1　何を求める仕事ですか").grid(row=0, column=0, sticky="w")
        self.goal = tk.StringVar(win, plan.get("purpose", ""))
        ttk.Entry(header, textvariable=self.goal).grid(row=0, column=1, sticky="ew", padx=10)
        self.output = tk.StringVar(win, NAMES.get(plan.get("result"), "整数"))
        ttk.Combobox(header, state="readonly", width=11, values=list(TYPES)[:3],
                     textvariable=self.output).grid(row=0, column=2)
        docs = state["sources"]
        info = "資料　" + ("、".join(f"{s['id']} {s['title']}" for s in docs)[:110] or "先に資料を追加してください")
        ttk.Label(header, text=info, wraplength=740).grid(row=1, column=0, columnspan=3, sticky="w", pady=5)
        questions = [q["question"] for q in state["questions"]] or confirmation_requests(state)
        cue = "　".join(questions)[:160] if questions else "必要な補足があれば、先に回答を記録します。"
        ttk.Label(header, text=cue, wraplength=730).grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Label(header, text="担当者の回答・補足").grid(row=3, column=0, sticky="w")
        self.note = tk.StringVar(win)
        ttk.Entry(header, textvariable=self.note).grid(row=3, column=1, sticky="ew", padx=10, pady=6)
        ttk.Button(header, text="手元に記録", command=self.record).grid(row=3, column=2)

        strip = ttk.Frame(win, padding=(18, 7))
        strip.grid(row=1, column=0, sticky="ew")
        ttk.Label(strip, text="2　使う入力項目と処理の単位").pack(side="left")
        self.table = tk.StringVar(win, next(k for k, v in TABLES.items() if v == plan.get("table", "job")))
        ttk.Combobox(strip, textvariable=self.table, values=list(TABLES),
                     state="readonly", width=26).pack(side="left", padx=12)
        ttk.Button(strip, text="項目を追加", command=self.add).pack(side="right")
        self.request = ttk.Button(strip, text="項目案を依頼", command=self.ask)
        self.request.pack(side="right", padx=8)
        ttk.Button(strip, text="送信内容", command=lambda: self.ask(True)).pack(side="right")
        canvas = tk.Canvas(win, highlightthickness=0)
        canvas.grid(row=2, column=0, sticky="nsew", padx=(18, 36))
        bar = ttk.Scrollbar(win, orient="vertical", command=canvas.yview)
        bar.grid(row=2, column=0, sticky="nse", padx=15)
        canvas.configure(yscrollcommand=bar.set)
        body = self.body = ttk.Frame(canvas)
        frame = canvas.create_window(0, 0, window=body, anchor="nw")
        body.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(frame, width=e.width))
        for i, label in enumerate(("項目名", "種類", "単位", "下限", "上限", "区分（カンマ区切り）", "")):
            ttk.Label(body, text=label).grid(column=i, row=0, sticky="w", padx=3)
        for index in (0, 5):
            body.columnconfigure(index, weight=1)
        self.rows = {}
        self.last = 0
        for spec in plan.get("fields", [{}]):
            self.add(spec)
        footer = ttk.Frame(win, padding=(18, 12))
        footer.grid(row=3, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        self.status = tk.StringVar(win, "全項目が必須です。明細を集計する場合は1行以上必要です。")
        ttk.Label(footer, textvariable=self.status, wraplength=730).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(footer, text="項目案は資料を1回、候補作成は資料と入力の定義を最大2回、設定先に送ります。",
                  wraplength=730).grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 10))
        ttk.Button(footer, text="閉じる", command=win.destroy).grid(row=2, column=0, sticky="w")
        ttk.Button(footer, text="候補作成の送信内容", command=lambda: self.compose(True)).grid(row=2, column=1, padx=10)
        self.create = ttk.Button(footer, text="この項目で候補を作る", command=self.compose)
        self.create.grid(row=2, column=2)
        if session.agent.llm.provider is None:
            self.create.configure(state="disabled")
            self.request.configure(state="disabled")
            self.status.set("オフラインです。回答の記録と送信内容の確認ができます。")
        win.grab_set()

    def add(self, spec=None):
        if len(self.rows) >= 32:
            self.status.set("入力項目は32個までです。")
            return
        spec = spec or {}
        self.last += 1
        index = self.last
        values = [spec.get("label", ""), NAMES.get(spec.get("type"), "整数"), spec.get("unit", ""),
                  spec.get("min", ""), spec.get("max", ""), options_text(spec.get("choices", []))]
        row = []
        for i, width in enumerate((15, 11, 7, 8, 8, 20)):
            if i == 1:
                entry = ttk.Combobox(self.body, values=list(TYPES), width=width, state="readonly")
                entry.set(values[i])
            else:
                entry = ttk.Entry(self.body, width=width)
                entry.insert(0, str(values[i]))
            entry.grid(row=index, column=i, sticky="ew", padx=3, pady=4)
            row.append(entry)
        button = ttk.Button(self.body, text="削除", width=5, command=lambda: self.remove(index))
        button.grid(row=index, column=6, padx=3)
        self.rows[index] = row + [button]

    def remove(self, index):
        for widget in self.rows.pop(index):
            widget.destroy()

    def plan(self):
        specs = []
        for row in self.rows.values():
            label, kind, unit, lo, hi, choices = (w.get().strip() for w in row[:6])
            field = {"label": label, "type": TYPES[kind]}
            if unit:
                field["unit"] = unit
            for key, value in (("min", lo), ("max", hi)):
                if value:
                    field[key] = decode(value)
            if choices:
                try:
                    labels = next(csv.reader([choices], skipinitialspace=True, strict=True))
                except csv.Error as exc:
                    raise Problem("invalid_choices", label) from exc
                field["choices"] = [s.strip() if field["type"] in ("text", "date") else decode(s) for s in labels]
            specs.append(field)
        plan = dict(purpose=self.goal.get().strip(), fields=specs, result=TYPES[self.output.get()],
                    table=TABLES[self.table.get()])
        return composition.parse_plan(plan)[0]

    def record(self):
        try:
            domain = self.session.domain
            reply = self.note.get().strip()
            source = domain.source("担当者の回答", reply, "user")
            self.session.last_review = None
            self.session.can_adopt = False
            self.key = composition.stamp(domain.inspect(for_learner=True))
            self.note.set("")
            self.status.set(f"{source['id']} に回答を記録しました。項目と範囲を再確認してください。")
        except Problem as exc:
            self.status.set(failure(exc.report()))
        except (OSError, sqlite3.Error) as exc:
            self.status.set(str(exc))

    def ask(self, preview=False):
        if self.note.get().strip():
            self.status.set("先に「手元に記録」で回答を登録してください。")
            return
        command = "/outline " + self.goal.get().strip()
        if preview:
            self.preview(command, self.window)
            return
        self.window.destroy()
        self.submit(command)

    def compose(self, preview=False):
        try:
            if self.note.get().strip():
                self.status.set("先に「手元に記録」で回答を登録してください。")
                return
            state = self.session.domain.inspect(for_learner=True)
            require(composition.stamp(state) == self.key, "stale_outline")
            plan = self.plan()
            composition.requests(state, plan)
            self.session.outline = (plan, self.key)
            if preview:
                self.preview("/compose", self.window)
                return
            self.window.destroy()
            self.submit("/compose")
        except Problem as exc:
            self.status.set(failure(exc.report()))
        except (OSError, sqlite3.Error) as exc:
            self.status.set(str(exc))
