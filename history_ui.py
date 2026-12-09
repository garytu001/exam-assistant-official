"""錯題本、每次交卷的正確率與原有作答明細。"""
import json
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from paper_images import MARKER
from practice import MODES, is_correct
from question_parser import LETTERS


def rate(correct, graded):
    return f"{correct / graded:.1%}（{correct}/{graded}）" if graded else "未計分"


def trend_summary(results, compare):
    graded = sum(row[4] for row in results)
    correct = sum(row[5] for row in results)
    scored = [row for row in results if row[4]]
    overall = f"累計正確率 {rate(correct, graded)}　｜　已交卷 {len(results)} 次"
    if not results:
        return "尚無符合條件的交卷紀錄。", ""
    if not scored:
        return overall, "此範圍的交卷紀錄都沒有可計分題目。"
    if not compare:
        return overall, "選擇同一練習範圍或出題方式，即可比較最近兩次正確率。"
    if len(scored) < 2:
        return overall, "再完成一次有可計分題目的練習，即可比較。"
    previous, latest = scored[-2:]
    delta = (latest[5] / latest[4] - previous[5] / previous[4]) * 100
    change = "持平" if abs(delta) < .05 else f"{'上升' if delta > 0 else '下降'} {abs(delta):.1f} 個百分點"
    return overall, f"最近兩次可計分　{rate(previous[5], previous[4])} → {rate(latest[5], latest[4])}　｜　{change}"


class HistoryPanel(ttk.Frame):
    def __init__(self, parent, db, render):
        super().__init__(parent)
        self.pack(fill="both", expand=True)
        self.db, self.render = db, render
        self.points = []
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True)
        self.wrong_tab, self.trend_tab, self.raw_tab = [
            ttk.Frame(self.tabs, padding=9) for _ in range(3)]
        for tab, label in zip((self.wrong_tab, self.trend_tab, self.raw_tab),
                              ("錯題本", "正確率趨勢", "作答明細")):
            self.tabs.add(tab, text=label)
        self._build_mistakes()
        self._build_trend()
        self.raw = self._table(self.raw_tab, [
            ("作答時間", 170), ("試卷", 310), ("題號", 60), ("作答", 72), ("答案", 86)
        ], 15)
        self.tabs.bind("<<NotebookTabChanged>>", lambda event: self.refresh())

    def _bar(self, parent):
        bar = ttk.Frame(parent)
        bar.pack(fill="x", pady=(0, 7))
        return bar

    def _picker(self, parent, label, values, callback, width=14, expand=False):
        ttk.Label(parent, text=label).pack(side="left", padx=(0, 6))
        picker = ttk.Combobox(parent, state="readonly", values=values, width=width)
        picker.current(0)
        picker.pack(side="left", fill="x" if expand else "none", expand=expand, padx=(0, 8))
        picker.bind("<<ComboboxSelected>>", lambda event: callback())
        return picker

    def _text(self, parent):
        area = ScrolledText(parent, wrap="word", height=5, padx=10, pady=8, state="disabled")
        area.pack(fill="both", expand=True)
        return area

    def _table(self, parent, columns, height):
        container = ttk.Frame(parent)
        container.pack(fill="both", expand=True)
        table = ttk.Treeview(container, show="headings", columns=tuple(range(len(columns))),
                             selectmode="browse", height=height)
        for col, (title, width) in enumerate(columns):
            table.heading(col, text=title)
            names = title in ("試卷", "練習範圍")
            table.column(col, width=width, minwidth=40, stretch=names,
                         anchor="w" if names else "center")
        scroll = ttk.Scrollbar(container, command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(side="left", fill="both", expand=True)
        return table

    def _build_mistakes(self):
        tab = self.wrong_tab
        bar = self._bar(tab)
        self.wrong_paper = self._picker(bar, "試卷", ("全部試卷",), self._show_mistakes, expand=True)
        self.wrong_filter = self._picker(bar, "狀態", ("待複習", "曾答錯（全部）", "最近已答對"),
                                         self._show_mistakes, width=16)
        self.wrong_summary = ttk.Label(tab)
        self.wrong_summary.pack(anchor="w", pady=(0, 6))
        panes = ttk.Panedwindow(tab, orient="vertical")
        panes.pack(fill="both", expand=True)
        upper, lower = ttk.Frame(panes), ttk.Frame(panes)
        panes.add(upper, weight=1)
        panes.add(lower, weight=2)
        self.wrong_table = self._table(upper, (("試卷", 255), ("原卷題號", 76), ("答錯", 48),
                                              ("正確率", 100), ("最近答錯", 152)), height=4)
        self.wrong_table.bind("<<TreeviewSelect>>", self._show_question)
        self.detail = self._text(lower)

    def _build_trend(self):
        tab = self.trend_tab
        bar = self._bar(tab)
        self.trend_paper = self._picker(bar, "練習範圍", ("全部範圍",), self._show_trend, expand=True)
        self.trend_mode = self._picker(bar, "出題方式", ("全部方式", *MODES), self._show_trend, width=15)
        self.trend_total = ttk.Label(tab, font=("Microsoft JhengHei UI", 12, "bold"))
        self.trend_total.pack(anchor="w", pady=(0, 4))
        self.trend_change = ttk.Label(tab)
        self.trend_change.pack(anchor="w", pady=(0, 5))
        self.chart = tk.Canvas(tab, background="white", highlightthickness=0, height=106)
        self.chart.pack(fill="x", pady=(0, 5))
        self.chart.bind("<Configure>", lambda event: self._draw_chart())
        ttk.Label(tab, text="圖表顯示最近 12 次可計分練習。題數或難度不同時，請搭配明細判讀。",
                  foreground="#52657a").pack(anchor="w", pady=(0, 3))
        ttk.Label(tab, text="舊版的逐題作答仍可在錯題本和作答明細查看。每次交卷的趨勢從此版開始累積。",
                  foreground="#52657a").pack(anchor="w", pady=(0, 5))
        self.trend_table = self._table(tab, (("交卷時間", 145), ("練習範圍", 205), ("方式", 95),
                                             ("正確率", 114), ("待補", 45)), height=3)

    def _papers(self, picker, *, include_scopes=False):
        selection = self._value(picker)
        values = self.db.papers()
        if include_scopes:
            values = sorted(set(values) | set(self.db.result_scopes()))
        picker.configure(values=("全部範圍" if include_scopes else "全部試卷", *values))
        picker.current(values.index(selection) + 1 if selection in values else 0)

    @staticmethod
    def _value(picker):
        return picker.get() if picker.current() > 0 else None

    def refresh(self):
        selected = self.tabs.select()
        if selected == str(self.wrong_tab):
            self._papers(self.wrong_paper)
            self._show_mistakes()
        elif selected == str(self.trend_tab):
            self._papers(self.trend_paper, include_scopes=True)
            self._show_trend()
        else:
            self.raw.delete(*self.raw.get_children())
            for stamp, paper, num, choice, key in self.db.history():
                self.raw.insert("", "end", values=(stamp, paper, num, choice or "未答", key or "待補"))
            if not self.raw.get_children():
                self.raw.insert("", "end", values=("", "尚無作答紀錄。", "", "", ""))


    def _show_mistakes(self):
        table = self.wrong_table
        previous = table.selection()
        table.delete(*table.get_children())
        mistakes = self.db.mistakes(self._value(self.wrong_paper))
        pending = sum(data["last_wrong"] for _, _, _, data in mistakes)
        self.wrong_summary.configure(text=f"待複習 {pending} 題　｜　最近已答對 {len(mistakes) - pending} 題")
        status = self.wrong_filter.current()
        for qid, paper, num, data in mistakes:
            if (status == 0 and not data["last_wrong"]) or (status == 2 and data["last_wrong"]):
                continue
            accuracy = rate(data["graded"] - data["errors"], data["graded"])
            table.insert("", "end", iid=str(qid),
                         values=(paper, num, data["errors"], accuracy, data["last_error"]))
        if previous and table.exists(previous[0]):
            table.selection_set(previous[0])
            table.see(previous[0])
        self._show_question()

    def _show_question(self, event=None):
        selection = self.wrong_table.selection()
        if not selection:
            message = "選擇一題可查看題目與歷次作答。" if self.wrong_table.get_children() else "目前沒有符合條件的錯題。"
            self.render(self.detail, message)
            return
        qid = int(selection[0])
        paper, num, stem, opts, key = self.db.question(qid)
        history = []
        for stamp, choice, answer in self.db.question_history(qid):
            result = is_correct(choice, answer)
            status = "待補" if result is None else "答對" if result else "答錯"
            history.append(f"{stamp}　{status}　作答 {choice or '未答'}　當時答案 {answer or '待補'}")
        options = "" if MARKER.fullmatch(stem) else "\n" + "\n".join(
            f"{letter}. {text}" for letter, text in zip(LETTERS, json.loads(opts)))
        content = (f"{paper}　原卷第 {num} 題\n目前答案：{key or '待補'}\n\n{stem}{options}"
                   + "\n\n歷次作答（由新到舊）\n" + "\n".join(history))
        try:
            self.render(self.detail, content)
        except (OSError, ImportError):
            self.render(self.detail, MARKER.sub("原卷圖片無法顯示，請確認試題截圖與 Pillow 套件。", content))
        self.detail.yview_moveto(0)

    def _show_trend(self):
        paper, mode = self._value(self.trend_paper), self._value(self.trend_mode)
        results = self.db.practice_results(paper, mode)
        total, change = trend_summary(results, bool(paper or mode))
        self.trend_total.configure(text=total)
        self.trend_change.configure(text=change)
        self.points = [(row[0], row[5], row[4]) for row in results if row[4]][-12:]
        self._draw_chart()
        self.trend_table.delete(*self.trend_table.get_children())
        for time, name, mode, total, graded, correct in reversed(results):
            self.trend_table.insert("", "end", values=(time, name, mode, rate(correct, graded), total - graded))

    def _draw_chart(self):
        chart = self.chart
        width, height = chart.winfo_width(), chart.winfo_height()
        chart.delete("all")
        if width < 90 or height < 60:
            return
        left, right, top, bottom = 48, width - 24, 15, height - 25
        for percent in (0, 50, 100):
            y = bottom - (bottom - top) * percent / 100
            chart.create_line(left, y, right, y, fill="#e2e9f1")
            chart.create_text(left - 6, y, text=f"{percent}%", anchor="e", fill="#52657a")
        if not self.points:
            chart.create_text((left + right) / 2, (top + bottom) / 2 - 10,
                              text="完成練習後會顯示正確率", fill="#52657a")
            return
        coordinates = []
        for index, (_, correct, graded) in enumerate(self.points):
            x = (left + right) / 2 if len(self.points) == 1 else left + index * (right - left) / (len(self.points) - 1)
            coordinates.append((x, bottom - (bottom - top) * correct / graded))
        if len(coordinates) > 1:
            chart.create_line(*(value for pair in coordinates for value in pair), fill="#166b92", width=2)
        for index, (x, y) in enumerate(coordinates):
            chart.create_oval(x - 4, y - 4, x + 4, y + 4, fill="#166b92", outline="")
            if index in (0, len(coordinates) - 1):
                chart.create_text(x, bottom + 13, text=self.points[index][0][5:10], fill="#52657a")
