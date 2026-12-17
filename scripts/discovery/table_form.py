"""Choose a table, its business key and field bindings entirely on this computer."""
import sqlite3
import tkinter as tk
from tkinter import ttk

from .common import Problem, require
from .concepts import concept_for
from .present import failure


class TableForm:
    def __init__(self, parent, domain, on_ready, submit, previous=None, online=False):
        self.domain, self.on_ready, self.submit = domain, on_ready, submit
        state = domain.inspect()
        require(state["active"], "no_adopted_model")
        docs = [d for d in reversed(state["sources"]) if d["title"].lower().endswith((".csv", ".tsv", ".xlsx"))
                or ("\n" in d["text"] and ("," in d["text"] or "\t" in d["text"]))]
        require(docs, "no_table")
        previous = previous or {}
        self.ids = [d["id"] for d in docs]
        self.info = self.reuse = None
        self.fields = {}
        win = self.window = tk.Toplevel(parent)
        win.title("表から試算 — " + state["active"]["model"]["purpose"][:38])
        win.transient(parent)
        win.grab_set()
        win.minsize(720, 520)
        frame = ttk.Frame(win, padding=18)
        frame.pack(fill="both", expand=True)
        self.message = tk.StringVar(win)
        ttk.Label(frame, text="表の列と業務の項目を対応付ける", font=("TkDefaultFont", 13, "bold")).pack(anchor="w")
        line = ttk.Frame(frame)
        line.pack(fill="x", pady=(16, 8))
        self.source = ttk.Combobox(line, state="readonly", width=36,
                                   values=[d["id"] + "　" + d["title"] for d in docs])
        self.source.current(self.ids.index(previous["source"]) if previous.get("source") in self.ids else 0)
        self.source.pack(side="left", fill="x", expand=True)
        self.source.bind("<<ComboboxSelected>>", self.load)
        ttk.Label(line, text="見出し行").pack(side="left", padx=8)
        self.header = ttk.Spinbox(line, from_=1, to=256, width=4, command=self.load)
        self.header.set(str(previous.get("header_row", 1)))
        self.header.pack(side="left")
        self.header.bind("<Return>", self.load)
        ttk.Button(line, text="読み直す", command=self.load).pack(side="left", padx=6)
        self.hint = ttk.Label(frame, textvariable=self.message, wraplength=720)
        self.hint.pack(fill="x", pady=5)
        actions = ttk.Frame(frame)
        actions.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(actions, text="閉じる", command=win.destroy).pack(side="left")
        if online:
            ttk.Button(actions, text="見出しと採用版を送って提案を依頼", command=self.suggest).pack(side="left", padx=8)
        ttk.Button(actions, text="対応と原表の例を確認", command=self.preview).pack(side="right")
        self.repeat = ttk.Button(actions, text="確認済みの対応で試算", command=self.calculate, state="disabled")
        self.repeat.pack(side="right", padx=8)
        canvas = tk.Canvas(frame, highlightthickness=0, width=745, height=335)
        bar = ttk.Scrollbar(frame, command=canvas.yview)
        bar.pack(side="right", fill="y")
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(fill="both", expand=True)
        self.area = ttk.Frame(canvas, padding=(0, 4))
        item = canvas.create_window(0, 0, anchor="nw", window=self.area)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(item, width=e.width))
        self.area.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        win.bind("<Escape>", lambda _: win.destroy())
        self.load(previous=previous)

    def selection(self):
        start = self.header.get().strip()
        require(start.isascii() and start.isdigit() and len(start) < 4, "invalid_header_row")
        return self.ids[self.source.current()], int(start)

    def load(self, _event=None, previous=None):
        self.info = self.reuse = None
        self.repeat.configure(state="disabled")
        for child in self.area.winfo_children():
            child.destroy()
        self.fields.clear()
        try:
            data = self.info = self.domain.table_options(*self.selection())
        except (Problem, OSError, sqlite3.Error) as exc:
            self.message.set(failure(exc.report()) if isinstance(exc, Problem) else str(exc))
            return
        self.reuse = data.get("reuse")
        binding = previous or data.get("binding") or data["suggestion"]["binding"]
        self.area.columnconfigure(1, weight=1)

        def entry(group, name, label, selected):
            row = len(self.fields)
            ttk.Label(self.area, text=label, wraplength=335).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=6)
            field = ttk.Combobox(self.area, state="readonly", values=["", *data["headers"]], width=23)
            field.set(selected)
            field.grid(row=row, column=1, sticky="ew", padx=(0, 10))
            self.fields[(group, name)] = field
            sample = ttk.Label(self.area, width=21, wraplength=150)
            sample.grid(row=row, column=2, sticky="w")

            def update(_event=None):
                key = field.get()
                cells = [str(r.get(key))[:28] if r.get(key) not in ("", None) else "空欄" for r in data["sample"]]
                sample.configure(text=" ／ ".join(cells) if key else "対応なし")
                self.repeat.configure(state="normal" if self.can_repeat() else "disabled")
            field.bind("<<ComboboxSelected>>", update)
            update()

        entry("key", "", "案件番号の列\n同じ番号の明細をまとめます", binding.get("key", ""))
        model = data["model"]
        for group, label, key in (("inputs", "案件", "columns"), ("items", "明細", "item_columns")):
            for f in model.get(group, []):
                name = f["name"]
                unit = "（" + f["unit"] + "）" if f.get("unit") else ""
                concept = concept_for(model, group, name)
                desc = f"{label}　{f['meaning']}{unit}" + ("　任意" if f.get("optional") else "")
                if concept:
                    desc += "\n" + concept["relation"]
                entry(key, name, desc, binding.get(key, {}).get(name, ""))
        text = (f"確認済みの対応 {self.reuse} と同じ書式です。" if self.reuse
                else "見出しや先頭の区分からの仮の対応です。")
        if not self.reuse and not previous and data["suggestion"]["missing"]:
            text += "　選択が必要　" + "、".join(data["suggestion"]["missing"])[:80]
        self.message.set(text + "　右端は表の先頭の例です。意味と単位を照合してください。")
        self.repeat.configure(state="normal" if self.can_repeat() else "disabled")

    def binding(self):
        data = self.info
        require(data and self.selection() == (data["source"], data["header_row"]), "reload_header")
        binding = {k: data[k] for k in ("source", "version", "header_row")}
        binding["columns"] = {}
        for (group, name), field in self.fields.items():
            if field.get():
                if group == "key":
                    binding[group] = field.get()
                else:
                    binding.setdefault(group, {})[name] = field.get()
        return binding

    def can_repeat(self):
        if not self.reuse:
            return False
        previous = {"header_row": 1, "item_columns": {}, **self.info["binding"]}
        try:
            return previous == {"item_columns": {}, **self.binding()}
        except Problem:
            return False

    def preview(self):
        try:
            data = self.domain.run_table(**self.binding())
        except (Problem, OSError, sqlite3.Error) as exc:
            self.message.set(failure(exc.report()) if isinstance(exc, Problem) else str(exc))
            return
        self.window.destroy()
        self.on_ready(data["id"])

    def calculate(self):
        if not self.can_repeat():
            self.message.set("列の対応か見出し行が変わりました。再確認してください。")
            return
        self.window.destroy()
        self.submit(f"/reuse {self.info['source']} {self.reuse}")

    def suggest(self):
        try:
            source, start = self.selection()
            self.binding()
        except Problem as exc:
            self.message.set(failure(exc.report()))
            return
        self.window.destroy()
        self.submit(f"/match {source} {start}")
