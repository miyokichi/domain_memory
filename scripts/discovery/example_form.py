"""Collect an independent expected result before running the local example."""
import re
import sqlite3
import tkinter as tk
from tkinter import ttk

from .common import Problem, decode, encode, require
from .present import REASONS, failure
from .tables import _type


class ExampleForm:
    def __init__(self, parent, domain, version, token, on_record=None):
        self.domain, self.version, self.token = domain, version, token
        self.on_record = on_record
        draft = domain.review(version)
        require(draft["current"] and draft["token"] == token, "stale_candidate")
        require(draft["report"]["passed"], "failed_checks")
        model = draft["arguments"]["model"]
        self.result_type = model.get("result_type")
        self.suggestions = draft["independent"].get("suggestions", [])
        self.position = 0
        self.filled = None
        closed = draft["independent"].get("closed")
        self.rows = []
        win = self.window = tk.Toplevel(parent)
        win.title(("全組合せを検査 — " if closed else "別の例で検査 — ") + version)
        win.transient(parent)
        win.geometry("760x610")
        win.minsize(570, 400)
        win.columnconfigure(0, weight=1)
        win.rowconfigure(1, weight=1)
        intro = (f"全{closed['total']}通りの正解を資料から独立に入力します。" if closed else
                 f"候補 {version} の試験にない例と正解を入力します。")
        ttk.Label(win, padding=(16, 12), wraplength=660,
                  text=intro + "手元に保存し、学習者には送信しません。\n"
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
        ttk.Label(footer, text="手元の正解").grid(row=0, column=0, sticky="w")
        self.expected = ttk.Entry(footer)
        self.expected.grid(row=0, column=1, sticky="ew", padx=8)
        self.hold = tk.BooleanVar(win, False)
        ttk.Checkbutton(footer, text="保留が正解", variable=self.hold).grid(row=0, column=2)
        self.message = tk.StringVar(win, f"全組合せの照合　残り {len(closed['remaining'])} 通り" if closed else
                                    "空欄は未入力として扱います。")
        ttk.Label(footer, textvariable=self.message, wraplength=600,
                  padding=(0, 10)).grid(row=1, column=0, columnspan=3, sticky="w")
        ttk.Button(footer, text="保存して検査", command=self.check).grid(row=2, column=0, sticky="w")
        if self.suggestions:
            ttk.Button(footer, text="未検査の入力例を使う", command=self.suggest).grid(row=2, column=1)
        ttk.Button(footer, text="閉じる", command=win.destroy).grid(row=2, column=2, sticky="e")
        win.bind("<Escape>", lambda _: win.destroy())
        win.grab_set()
        if closed:
            self.next_case(closed)

    def next_case(self, table):
        if not table["remaining"]:
            return
        self.fill(table["remaining"][0])

    def fill(self, case):
        for key, (entry, _) in self.job.items():
            raw = case.get(key)
            value = "" if raw is None else str(raw).lower() if type(raw) is bool else str(raw)
            if isinstance(entry, ttk.Combobox):
                entry.set(value)
            else:
                entry.delete(0, "end")
                entry.insert(0, value)
        if self.detail:
            self.entries.delete(0, "end")
            self.rows = list(case.get("items", []))
            self.empty.set("items" in case and not self.rows)
            for row in self.rows:
                self.entries.insert("end", encode(row))
        self.expected.delete(0, "end")
        self.hold.set(False)
        self.expected.focus_set()

    def user_input(self):
        return encode([self.values(self.job), self.rows, self.detail and self.empty.get()])

    def suggest(self):
        if not self.suggestions:
            self.message.set("現在の提案例を検査しました。ご自身の入力でも確認できます。")
            return
        if self.expected.get().strip() or self.hold.get() or any(e.get() for e, _ in self.detail.values()):
            self.message.set("編集中の正解や明細を確認してください。入力は変更していません。")
            return
        filled = any(e.get() for e, _ in self.job.values()) or self.rows or (self.detail and self.empty.get())
        if filled and self.user_input() != self.filled:
            self.message.set("入力中の値があります。提案例を使うには先に欄を空にしてください。")
            return
        index = self.position % len(self.suggestions)
        example = self.suggestions[index]
        self.fill(example["input"])
        self.filled = self.user_input()
        self.position += 1
        self.message.set(f"例 {index + 1}/{len(self.suggestions)}　{example['reason']}\n"
                         "適用できるかを確認し、資料から求めた正解を入力してください。もう一度押すと次の例です。")

    @staticmethod
    def fields(form, specs):
        widgets = {}
        for spec in specs:
            row = ttk.Frame(form)
            row.pack(fill="x", pady=3)
            choices = spec.get("choices")
            if spec["type"] == "boolean":
                choices = [str(v).lower() for v in (choices or [True, False])]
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
        if not expected and not self.hold.get():
            self.message.set("手元の正解を入力するか「保留が正解」を選んでください。")
            return
        try:
            if self.hold.get():
                expected = None
            elif self.result_type != "text" and (expected.startswith('"') or
                    re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?", expected)):
                expected = decode(expected)
            record = self.domain.verify_example(self.version, self.token, inputs, expected)
            review = self.domain.review(self.version)
            self.token = review["token"]
            self.suggestions = review["independent"].get("suggestions", [])
            self.position = 0
            if self.on_record:
                self.on_record(review)
        except Problem as exc:
            self.message.set(failure(exc.report()))
            return
        except (OSError, sqlite3.Error):
            self.message.set("業務の保存先を確認してください。")
            return
        output = record["actual"]
        if "error" in output:
            self.message.set(f"不一致　{record['id']}　実行失敗　" + failure(output))
            return
        actual = output["result"]
        reason = output.get("reason", "")
        result = (f"保留　{REASONS.get(reason, reason)} {output.get('field', '')}" if actual is None else
                  f"結果　{actual}　根拠 {output.get('basis', '')}")
        label = "一致" if record["matched"] else "不一致　このままでは採用できません"
        note = ""
        table = review["independent"].get("closed")
        if table:
            note = f"　全組合せの照合　残り {len(table['remaining'])} 通り"
            if record["matched"]:
                self.next_case(table)
        self.message.set(f"{label}　{record['id']}\n{result}" + note)
