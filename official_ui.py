"""官方試卷選擇與背景下載視窗。"""
from queue import Empty, Queue
from threading import Thread
import re
import tkinter as tk
from tkinter import ttk, messagebox

from paper_images import read_questions
from file_reader import read_file
from official_source import GROUP, YEARS, catalogue, download
from question_parser import parse, answer_map, paper_code


class DownloadWindow(tk.Toplevel):
    def __init__(self, app, directory):
        super().__init__(app.root)
        self.app = app
        self.directory = directory
        self.title("下載考選部官方考題")
        self.transient(app.root)
        self.grab_set()
        self.entries = {}
        self.busy = False
        self.boxes = []
        for i, label in enumerate(("年度", "考試", "類科", "科目")):
            ttk.Label(self, text=label).grid(row=i, column=0, padx=12, pady=7)
            if i == 2:
                box = ttk.Entry(self, width=48)
                box.insert(0, GROUP)
                box.configure(state="readonly")
            else:
                box = ttk.Combobox(self, state="readonly", width=48)
            box.grid(row=i, column=1, padx=12, pady=7)
            self.boxes.append(box)
            box.bind("<<ComboboxSelected>>", lambda event, index=i: self.changed(index))
        self.boxes[0]["values"] = list(YEARS)
        self.boxes[0].current(0)
        self.status = tk.StringVar()
        ttk.Label(self, textvariable=self.status, wraplength=460).grid(row=4,columnspan=2,pady=6)
        self.refresh = ttk.Button(self,text="更新官方目錄",command=self.reload)
        self.refresh.grid(row=5,column=0,padx=8,pady=10)
        self.go = ttk.Button(self,text="下載並匯入",command=self.start)
        self.go.grid(row=5,column=1,pady=10)
        self.reload()

    def changed(self, index):
        if index == 0:
            self.reload()
            return
        for i in range(index+1,4):
            if i == 2:
                continue
            selected = tuple(b.get() for b in self.boxes[1:i])
            values = sorted({k[i-1] for k in self.entries if k[:i-1] == selected})
            box = self.boxes[i]
            box["values"] = values
            preferred = ("", "高考三級", "財稅行政", "稅務法規")[i]
            box.set(preferred if preferred in values else next(iter(values), ""))

    def run(self, task, done, status):
        if self.busy:
            return
        self.busy = True
        self.status.set(status)
        for widget in [*self.boxes,self.go,self.refresh]:
            widget.configure(state="disabled")
        results = Queue()
        def work():
            try:
                results.put((True,task()))
            except Exception as exc:
                results.put((False,str(exc)))
        def poll():
            try:
                ok, result = results.get_nowait()
            except Empty:
                self.after(80,poll)
                return
            self.busy = False
            self.refresh.configure(state="normal")
            for box in self.boxes:
                box.configure(state="readonly")
            try:
                if not ok:
                    raise ValueError(result)
                done(result)
            except Exception as exc:
                self.status.set("操作未完成，可重新選擇或重試。")
                messagebox.showerror("官方考題",str(exc),parent=self)
            if self.winfo_exists():
                self.go.configure(state="normal" if self.entries else "disabled")
        Thread(target=work,daemon=True).start()
        self.after(80,poll)

    def reload(self):
        year = int(self.boxes[0].get())
        self.entries = {}
        for box in (self.boxes[1], self.boxes[3]):
            box.set("")
            box["values"] = ()
        def ready(entries):
            self.entries = entries
            exams = sorted({k[0] for k in entries})
            self.boxes[1]["values"] = exams
            self.boxes[1].set("高考三級" if "高考三級" in exams else exams[0])
            self.changed(1)
            self.status.set("來源：考選部考畢試題查詢平臺")
        self.run(lambda: catalogue(year),ready,"正在讀取考選部科目清單…")

    def start(self):
        year, exam, group, subject = [box.get() for box in self.boxes]
        links = self.entries[(exam,group,subject)]
        name = f"{year}年{exam} {group} {subject}"
        folder = self.directory / re.sub(r'[<>:"/\\|?*]', "_", name)
        def retrieve():
            paths = download(folder,links)
            try:
                source = read_file(paths["Q"])
                skipped = []
                rows = read_questions(paths["Q"], source, skipped)
                if not rows or not any(all(row[2:6]) for row in rows):
                    raise ValueError("未辨識到文字型單選題。")
                note = "此科目沒有附答案。"
                kind = "M" if "M" in paths else "S"
                if kind in paths:
                    try:
                        answer = read_file(paths[kind])
                        qcode = paper_code(source,"")
                        acode = paper_code(answer,"",answer=True)
                        if qcode and acode and qcode != acode:
                            raise ValueError("試題與答案代號不一致")
                        keys = answer_map(answer)
                        if kind == "M" and "S" in paths:
                            standard = read_file(paths["S"])
                            standard_code = paper_code(standard, "", answer=True)
                            if not standard_code or standard_code == (acode or qcode):
                                # 純異動清單只列更正題。完整更正表的 # 不能回填舊答案。
                                if "題號" not in answer and keys:
                                    keys = {**answer_map(standard), **keys}
                        numbers = {row[0] for row in rows}
                        if len(numbers) != len(rows):
                            raise ValueError("試題含重複題號，請先核對原卷")
                        matched = numbers.intersection(keys)
                        if not matched:
                            raise ValueError("試題與答案沒有可配對的題號")
                        for row in rows:
                            row[-1] = keys.get(row[0], "")
                        label = "更正答案" if kind == "M" else "標準答案"
                        note = f"已依題號配對 {len(matched)} 題{label}。"
                        for description, missing in (("試題未辨識", keys.keys() - numbers),
                                                     ("答案待核對", numbers - keys.keys())):
                            if missing:
                                note += description + "：" + "、".join(map(str, sorted(missing))) + "。"
                    except Exception as exc:
                        note = f"答案待校對（{exc}）。"
                if skipped:
                    note += " 未匯入（圖表、題號或選項需核對）：" + "、".join(map(str, sorted(set(skipped)))) + "。"
                return rows, paper_code(source,""), note
            except Exception as exc:
                raise ValueError(f"PDF 已下載至 {folder}\n無法自動匯入：{exc}") from exc
        def ready(result):
            rows, code, note = result
            self.app.paper.set(name)
            self.app.paper_codes[name] = code
            self.app.render_rows(rows)
            self.app.status.set(f"已下載 {len(rows)} 題。{note}請校對後儲存題庫。")
            messagebox.showinfo("下載完成",f"{note}\n原始 PDF 位於：\n{folder}\n請校對後按「儲存題庫」。",parent=self)
            self.destroy()
        self.run(retrieve,ready,"正在下載官方 PDF 並解析試題…")
