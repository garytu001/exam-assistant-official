"""練習頁：獨立選卷、作答、續練與交卷後回顧。"""
import json
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from paper_images import MARKER
from paper_catalog import ALL_YEARS, year_label
from practice import FILTERS, MODES, PracticeSession, format_time, select_questions
from question_parser import LETTERS
from word_export import export_word


class PracticePanel(ttk.Frame):
    def __init__(self, parent, db, render, on_record):
        super().__init__(parent)
        self.pack(fill="both", expand=True)
        self.db, self.render, self.on_record = db, render, on_record
        self.session = None
        self.paused = False
        self._clock = time.monotonic()
        self._ticks = 0
        self.subject = tk.StringVar()
        self.year = tk.StringVar(value=ALL_YEARS)
        self.mode = tk.StringVar(value=MODES[0])
        self.count = tk.StringVar(value="10")
        self.pick = tk.StringVar()
        self.view = tk.StringVar(value="全部")
        self.notice = tk.StringVar(value="選擇科目與出題方式，即可開始練習。")
        self.overview = tk.StringVar()
        self.font_size = 13
        self._build()
        self.refresh_papers()
        self._restore()
        self._overview()
        self.show()
        self.winfo_toplevel().bind("<KeyPress>", self._key, add="+")
        self._timer_id = self.after(1000, self._tick)

    def _button(self, parent, text, command, **kwargs):
        button = ttk.Button(parent, text=text, command=lambda: self._run(command), **kwargs)
        button.pack(side="left", padx=(0, 5))
        return button

    def _run(self, command):
        try:
            command()
        except Exception as exc:
            messagebox.showerror("操作未完成", str(exc), parent=self)

    def _row(self, parent):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(0, 7))
        return row

    def _build(self):
        row = self._row(self)
        ttk.Label(row, text="科目").pack(side="left", padx=(0, 8))
        self.selector = ttk.Combobox(row, textvariable=self.subject, state="readonly", width=16)
        self.selector.pack(side="left", fill="x", expand=True)
        self.selector.bind("<<ComboboxSelected>>", lambda e: self._run(self._subject_changed))
        ttk.Label(row, text="年份").pack(side="left", padx=8)
        self.year_selector = ttk.Combobox(row, textvariable=self.year, state="readonly", width=13)
        self.year_selector.pack(side="left")
        self.year_selector.bind("<<ComboboxSelected>>", lambda e: self._run(self._overview))
        row = self._row(self)
        ttk.Combobox(row, textvariable=self.mode, values=MODES, state="readonly", width=12).pack(side="left", padx=(0, 8))
        ttk.Label(row, text="題數").pack(side="left")
        ttk.Spinbox(row, from_=1, to=999, textvariable=self.count, width=5).pack(side="left", padx=(5, 12))
        self._button(row, "開始練習", self.start)
        self.export_button = self._button(row, "匯出 Word", self.export)
        self.pause_button = self._button(row, "暫停", self.toggle_pause)
        self.clock_label = ttk.Label(row, text="用時 00:00")
        self.clock_label.pack(side="right")
        ttk.Label(self, textvariable=self.overview, foreground="#52657a").pack(anchor="w", pady=(0, 5))
        self.source_label = ttk.Label(self, text="", foreground="#52657a", wraplength=880)
        self.source_label.pack(anchor="w", pady=(0, 5))
        self.summary_label = ttk.Label(self, text="準備開始", font=("Microsoft JhengHei UI", 12, "bold"))
        self.summary_label.pack(anchor="w", pady=(0, 5))
        self.progress = ttk.Progressbar(self, maximum=1)
        self.progress.pack(fill="x", pady=(0, 9))

        body = ttk.Panedwindow(self, orient="horizontal")
        body.pack(fill="both", expand=True)
        main = ttk.Frame(body)
        side = ttk.Frame(body, width=225)
        body.add(main, weight=4)
        body.add(side, weight=1)
        row = self._row(main)
        self.title = ttk.Label(row, text="", font=("Microsoft JhengHei UI", 12, "bold"))
        self.title.pack(side="left")
        self._button(row, "放大", lambda: self.zoom(1), width=5)
        self._button(row, "縮小", lambda: self.zoom(-1), width=5)
        # 由下而上保留操作區；小視窗時題目區可捲動。
        footer = ttk.Frame(main)
        footer.pack(side="bottom", fill="x", pady=(7, 0))
        self.prev_button = self._button(footer, "上一題", lambda: self.move(-1))
        self.next_button = self._button(footer, "下一題", lambda: self.move(1))
        self.submit_button = self._button(footer, "交卷", self.submit)
        self.retry_button = self._button(footer, "重練本次錯題", self.retry)
        answers = ttk.Frame(main)
        answers.pack(side="bottom", fill="x", pady=(7, 0))
        self.answer_buttons = []
        for letter in LETTERS:
            button = ttk.Radiobutton(answers, text=letter, value=letter, variable=self.pick,
                                     command=lambda: self._run(self.choose))
            button.pack(side="left", padx=(0, 17))
            self.answer_buttons.append(button)
        self.clear_button = self._button(answers, "清除", lambda: self.answer(""), width=5)
        self.mark_button = self._button(answers, "☆ 標記", self.mark, width=9)
        self.display = ScrolledText(main, wrap="word", padx=16, pady=14, spacing3=8,
                                    font=("Microsoft JhengHei UI", self.font_size),
                                    background="#ffffff", relief="flat", width=35, height=5,
                                    state="disabled")
        self.display.pack(fill="both", expand=True)
        horizontal = ttk.Scrollbar(main, orient="horizontal", command=self.display.xview)
        horizontal.pack(side="bottom", fill="x")
        self.display.configure(xscrollcommand=horizontal.set)
        self.display.bind("<Configure>", self._resize)

        ttk.Label(side, text="題號總覽", font=("Microsoft JhengHei UI", 12, "bold")).pack(anchor="w", padx=8)
        self.filter = ttk.Combobox(side, textvariable=self.view, values=FILTERS[:3], state="readonly", width=15)
        self.filter.pack(fill="x", padx=8, pady=7)
        self.filter.bind("<<ComboboxSelected>>", lambda e: self._run(self.change_filter))
        table = ttk.Frame(side)
        table.pack(fill="both", expand=True, padx=(8, 0))
        self.nav = ttk.Treeview(table, columns=("num", "choice", "status"), show="headings", selectmode="browse", height=5)
        for name, text, width in (("num", "題次", 58), ("choice", "作答", 45), ("status", "狀態", 85)):
            self.nav.heading(name, text=text)
            self.nav.column(name, width=width, minwidth=40, anchor="center", stretch=name == "status")
        self.nav.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.nav.yview)
        scroll.pack(side="right", fill="y")
        self.nav.configure(yscrollcommand=scroll.set)
        for tag, color in (("答對", "#176445"), ("答錯", "#b12d31"), ("待補答案", "#806008")):
            self.nav.tag_configure(tag, foreground=color)
        self.nav.bind("<<TreeviewSelect>>", self._select)
        self.nav_note = ttk.Label(side, text="★ 代表已標記", foreground="#52657a")
        self.nav_note.pack(anchor="w", padx=8, pady=6)
        self.notice_label = ttk.Label(self, textvariable=self.notice, foreground="#52657a", wraplength=900)
        self.notice_label.pack(anchor="w", pady=(8, 3))
        self.help_label = ttk.Label(self, text="快捷鍵：F1–F4 作答　← → 換題　F6 標記　Backspace 清除　Ctrl+Enter 交卷（英文輸入時也可用 A–D／1–4、M）",
                                    foreground="#52657a", font=("Microsoft JhengHei UI", 9), wraplength=900)
        self.help_label.pack(anchor="w")
        self.bind("<Configure>", self._wrap_labels)

    def _wrap_labels(self, event):
        for label in (self.source_label, self.notice_label, self.help_label):
            label.configure(wraplength=max(240, event.width - 12))

    def refresh_papers(self, preferred=None):
        self.catalog = self.db.catalog()
        subjects = sorted({subject for subject, _ in self.catalog.values()})
        self.selector["values"] = subjects
        preferred_subject = self.catalog.get(preferred, ("", None))[0]
        if self.subject.get() not in subjects or (preferred_subject and not self.session):
            new_subject = preferred_subject or (subjects[0] if subjects else "")
            if new_subject != self.subject.get():
                self.year.set(ALL_YEARS)
            self.subject.set(new_subject)
        self._refresh_years()
        self._overview()

    def _subject_changed(self):
        self.year.set(ALL_YEARS)
        self._refresh_years()
        self._overview()

    def _refresh_years(self):
        years = {year for subject, year in self.catalog.values() if subject == self.subject.get()}
        values = [ALL_YEARS, *(year_label(year) for year in sorted(years, key=lambda y: y or 0, reverse=True))]
        self.year_selector["values"] = values
        if self.year.get() not in values:
            self.year.set(ALL_YEARS)

    def _selected_papers(self):
        subject, year = self.subject.get(), self.year.get()
        matching = [paper for paper, (name, number) in self.catalog.items()
                    if name == subject and (year == ALL_YEARS or year == year_label(number))]
        return sorted(matching, key=lambda paper: (-(self.catalog[paper][1] or 0), paper))

    def _overview(self):
        papers = self._selected_papers()
        pool, _ = self.db.pools(papers)
        stats = self.db.stats_for_papers(papers)
        unseen = sum(not stats.get(r[0], {}).get("attempts") for r in pool)
        wrong = sum(stats.get(r[0], {}).get("last_wrong", False) for r in pool)
        pending = sum(not r[4] for r in pool)
        self.overview.set(f"{len(papers)} 份原卷 · {len(pool)} 題　｜　未練習 {unseen} 題　｜　錯題 {wrong} 題　｜　待補答案 {pending} 題")

    def _restore(self):
        try:
            payload = self.db.load_draft()
            if payload:
                self.session = PracticeSession.from_payload(payload)
                subject, year = self.catalog.get(self.session.paper, ("", None))
                selected_subject = self.session.subject or subject
                if selected_subject in self.selector["values"]:
                    self.subject.set(selected_subject)
                    self.year.set(self.session.year_filter or year_label(year))
                    self._refresh_years()
                self.mode.set(self.session.mode)
                self.count.set(str(len(self.session.sheet)))
                self.paused = True
                self.notice.set("已恢復上次練習，按「繼續作答」接續；離開期間不計時。")
        except ValueError as exc:
            self.notice.set(str(exc))

    def start(self):
        papers = self._selected_papers()
        if not papers:
            raise ValueError("請先在題庫儲存試卷，再回到練習頁選科目。")
        try:
            count = int(self.count.get())
        except ValueError as exc:
            raise ValueError("題數請輸入正整數，例如 10。") from exc
        pool, sources = self.db.pools(papers)
        order = {paper: index for index, paper in enumerate(papers)}
        rows = select_questions(pool, self.mode.get(), count, self.db.stats_for_papers(papers),
                                original_order=lambda row: (order[sources[row[0]]], row[1]))
        if self.session and not self.session.finished and not messagebox.askyesno(
                "重新開始", "開始新練習會取代目前已保存的進度，確定重新開始？", parent=self):
            return
        subject, year = self.subject.get(), self.year.get()
        self._begin(rows, f"{subject}｜{year}", self.mode.get(), subject=subject, year_filter=year,
                    sources={row[0]: sources[row[0]] for row in rows})
        if len(rows) < count:
            self.notice.set(f"符合條件共 {len(rows)} 題，已全部加入；作答、標記與換題時自動保存。")

    def _begin(self, rows, paper, mode, **scope):
        session = PracticeSession(paper, mode, rows, **scope)
        self.db.save_draft(session.to_payload())
        self.session = session
        self.paused = False
        self._clock = time.monotonic()
        self.view.set("全部")
        self.notice.set("作答、標記與換題時自動保存。交卷後可篩選錯題並再次練習。")
        self.show()
        self.display.focus_set()

    def _sync_time(self):
        now = time.monotonic()
        if self.session and not self.session.finished and not self.paused:
            self.session.elapsed += now - self._clock
        self._clock = now

    def persist(self):
        self._sync_time()
        if self.session and not self.session.finished:
            self.db.save_draft(self.session.to_payload())

    def _tick(self):
        self._sync_time()
        if self.session:
            self.clock_label.configure(text=f"用時 {format_time(self.session.elapsed)}")
        self._ticks += 1
        if self._ticks % 10 == 0:
            try:
                self.persist()
            except Exception as exc:
                self.notice.set(f"進度尚未保存：{exc}")
        self._timer_id = self.after(1000, self._tick)

    def toggle_pause(self):
        if not self.session or self.session.finished:
            return
        self._sync_time()
        self.paused = not self.paused
        self.persist()
        self.notice.set("已暫停並保存進度。" if self.paused else "已繼續作答；進度自動保存。")
        self.show()

    def _enabled(self, button, enabled):
        button.configure(state="normal" if enabled else "disabled")

    def show(self, render=True):
        s = self.session
        active = bool(s and not s.finished and not self.paused)
        for button in self.answer_buttons + [self.clear_button]:
            self._enabled(button, active)
        self._enabled(self.mark_button, bool(s and not self.paused))
        self._enabled(self.pause_button, bool(s and not s.finished))
        self.pause_button.configure(text="繼續作答" if self.paused else "暫停")
        self._enabled(self.export_button, bool(s))
        self._enabled(self.submit_button, bool(s and not s.finished and not self.paused))
        self._enabled(self.retry_button, bool(s and s.finished and s.summary()["wrong"]))
        self.filter["values"] = FILTERS if s and s.finished else FILTERS[:3]
        visible = s.indices(self.view.get()) if s else []
        self._enabled(self.prev_button, bool(s and not self.paused and any(i < s.index for i in visible)))
        self._enabled(self.next_button, bool(s and not self.paused and any(i > s.index for i in visible)))
        if not s:
            self.title.configure(text="尚未開始練習")
            self.render(self.display, "選擇科目即可跨年份抽題。\n\n想練特定年度，可在「年份」選擇該年。")
            return
        scope = f"{s.subject} · {s.year_filter}" if s.subject else s.paper
        self.source_label.configure(text=f"本次 {scope}　｜　{s.mode}")
        info = s.summary()
        self.clock_label.configure(text=f"用時 {format_time(s.elapsed)}")
        score = f"{info['score']:.1f} 分" if info["score"] is not None else "無可計分題目"
        if s.finished:
            self.summary_label.configure(text=f"{score}　｜　答對 {info['correct']}／{info['graded']}　答錯 {info['wrong']}　待補 {info['pending']}")
        else:
            self.summary_label.configure(text=f"已答 {info['answered']}／{info['total']}　｜　未答 {info['total'] - info['answered']}　標記 {len(s.marked)}")
        self.progress.configure(maximum=len(s.sheet), value=info["answered"])
        qid, num, stem, opts, key, _ = s.sheet[s.index]
        self.title.configure(text=f"第 {s.index + 1}／{len(s.sheet)} 題 · 原卷 {num}")
        self.pick.set(s.choices[s.index])
        self.mark_button.configure(text="★ 已標記" if s.index in s.marked else "☆ 標記")
        if render:
            if self.paused:
                text = f"練習已暫停\n\n{s.paper}\n\n按上方「繼續作答」接續上次進度。"
            else:
                text = stem if MARKER.fullmatch(stem) else stem + "\n\n" + "\n\n".join(
                    f"{c}.　{v}" for c, v in zip(LETTERS, json.loads(opts)))
                text = f"原卷：{s.sources.get(qid, s.paper)}\n\n{text}"
                if s.finished:
                    text += f"\n\n──────── 作答回饋 ────────\n{s.status(s.index)}\n你的答案：{s.choices[s.index] or '未答'}\n正確答案：{key or '待補答案（本題不計分）'}"
            self.render(self.display, text, image_scale=self.font_size / 13)
            self.display.yview_moveto(0)
        self._update_nav()

    def _update_nav(self):
        s = self.session
        visible = s.indices(self.view.get())
        wanted = {str(i) for i in visible}
        for item in self.nav.get_children():
            if item not in wanted:
                self.nav.delete(item)
        for pos, i in enumerate(visible):
            values = (f"{'★' if i in s.marked else ''}{i + 1}", s.choices[i] or "—", s.status(i))
            if self.nav.exists(str(i)):
                self.nav.item(str(i), values=values, tags=(s.status(i),))
                self.nav.move(str(i), "", pos)
            else:
                self.nav.insert("", "end", iid=str(i), values=values, tags=(s.status(i),))
        if str(s.index) in wanted:
            if self.nav.selection() != (str(s.index),):
                self.nav.selection_set(str(s.index))
            self.nav.see(str(s.index))
        else:
            self.nav.selection_remove(*self.nav.selection())
        self.nav_note.configure(text=f"顯示 {len(visible)}／{len(s.sheet)} 題 · ★ 已標記" if visible else "此篩選沒有符合的題目")

    def _select(self, event):
        if self.paused or not self.nav.selection() or not self.session:
            return
        index = int(self.nav.selection()[0])
        if index != self.session.index:
            self._run(lambda: self.jump(index))

    def jump(self, index):
        if self.session and not self.paused:
            self.session.index = index
            self.persist()
            self.show()

    def change_filter(self):
        if self.session:
            visible = self.session.indices(self.view.get())
            if visible and self.session.index not in visible:
                self.session.index = visible[0]
            self.persist()
            self.show()

    def move(self, delta):
        if not self.session or self.paused:
            return
        s = self.session
        candidates = [i for i in s.indices(self.view.get()) if (i - s.index) * delta > 0]
        if candidates:
            self.jump(min(candidates) if delta > 0 else max(candidates))

    def choose(self):
        self.answer(self.pick.get())

    def answer(self, choice):
        if self.session and not self.session.finished and not self.paused:
            self.session.choices[self.session.index] = choice
            self.persist()
            self.show(render=False)

    def mark(self):
        if not self.session or self.paused:
            return
        s = self.session
        if s.index in s.marked:
            s.marked.remove(s.index)
        else:
            s.marked.add(s.index)
        self.persist()
        self.show(render=False)

    def submit(self):
        s = self.session
        if not s or s.finished or self.paused:
            return
        unanswered = [str(i + 1) for i, c in enumerate(s.choices) if not c]
        if unanswered:
            listing = "、".join(unanswered[:20]) + ("…" if len(unanswered) > 20 else "")
            if not messagebox.askyesno("尚有未答題", f"還有 {len(unanswered)} 題未答（題次 {listing}）。\n已知答案的未答題會計為答錯，確定交卷？", parent=self):
                self.view.set("未答")
                self.change_filter()
                return
        self._sync_time()
        self.db.record(s.sheet, s.choices, paper=s.paper, mode=s.mode)
        s.finished = True
        self.view.set("全部")
        self.notice.set(f"已交卷：{s.paper}。可用右側篩選檢查錯題；「重練本次錯題」會建立新的練習。")
        self.show()
        self._overview()
        self.on_record()

    def retry(self):
        s = self.session
        if s and s.finished:
            rows = [s.sheet[i] for i in s.indices("答錯")]
            if rows:
                self._begin(rows, s.paper, "只出錯題", subject=s.subject, year_filter=s.year_filter,
                            sources={row[0]: s.sources[row[0]] for row in rows if row[0] in s.sources})

    def zoom(self, delta):
        self.font_size = max(10, min(28, self.font_size + delta * 2))
        self.display.configure(font=("Microsoft JhengHei UI", self.font_size))
        if self.session and MARKER.search(self.session.sheet[self.session.index][2]):
            self.show()

    def _resize(self, event):
        if self.session and not self.paused and MARKER.search(self.session.sheet[self.session.index][2]):
            if hasattr(self, "_resize_id"):
                self.after_cancel(self._resize_id)
            self._resize_id = self.after(180, lambda: self._run(self.show))

    def _key(self, event):
        if not self.winfo_viewable() or event.widget.winfo_toplevel() != self.winfo_toplevel():
            return
        if isinstance(event.widget, (ttk.Entry, ttk.Combobox, ttk.Spinbox, tk.Entry)):
            return
        if isinstance(event.widget, tk.Text) and event.widget != self.display:
            return
        key = event.keysym.lower()
        if event.state & 4 and key == "return":
            self._run(self.submit)
            return "break"
        if event.state & (4 | 8):
            return
        commands = {"left": lambda: self.move(-1), "right": lambda: self.move(1),
                    "m": self.mark, "f6": self.mark, "backspace": lambda: self.answer("")}
        if key in "abcd" and len(key) == 1:
            self._run(lambda: self.answer(key.upper()))
        elif key in ("1", "2", "3", "4", "f1", "f2", "f3", "f4", "kp_1", "kp_2", "kp_3", "kp_4"):
            self._run(lambda: self.answer(LETTERS[int(key[-1]) - 1]))
        elif key in commands:
            self._run(commands[key])
        else:
            return
        return "break"

    def export(self):
        if not self.session:
            return
        mode = simpledialog.askinteger("Word 匯出", "1　空白考卷\n2　簡答表\n3　題目與完整答案", minvalue=1, maxvalue=3, parent=self)
        if mode:
            path = filedialog.asksaveasfilename(defaultextension=".docx", filetypes=[("Word", "*.docx")], parent=self)
            if path:
                export_word(path, self.session.sheet, mode, sources=self.session.sources)
                self.notice.set("已匯出 Word。")

    def close(self):
        """由主視窗先保存，再關閉資料庫與視窗。"""
        self.persist()
        self.after_cancel(self._timer_id)
