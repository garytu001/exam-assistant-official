import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from paper_images import MARKER, image_path, read_questions
from database import QuestionBank
from history_ui import HistoryPanel
from paper_catalog import normalize_subject, parse_year
from official_ui import DownloadWindow
from original_files import OriginalFiles, save_original
from practice_ui import PracticePanel
from file_reader import read_file
from question_parser import parse, answer_map, paper_code, LETTERS
import re

ROOT = Path(__file__).resolve().parent


class ClassificationDialog(simpledialog.Dialog):
    def __init__(self, parent, paper, subject, year, subjects):
        self.paper, self.subject, self.year, self.subjects = paper, subject, year, subjects
        super().__init__(parent, title="編輯科目與年份")

    def body(self, frame):
        ttk.Label(frame, text=self.paper, wraplength=440).grid(row=0, columnspan=2, sticky="w", pady=(0, 10))
        ttk.Label(frame, text="科目").grid(row=1, sticky="w", padx=(0, 8))
        self.subject_input = ttk.Combobox(frame, values=self.subjects, width=30)
        self.subject_input.set(self.subject)
        self.subject_input.grid(row=1, column=1, sticky="ew")
        ttk.Label(frame, text="年份").grid(row=2, sticky="w", pady=6)
        self.year_input = ttk.Entry(frame)
        if self.year is not None:
            self.year_input.insert(0, str(self.year))
        self.year_input.grid(row=2, column=1, sticky="ew")
        ttk.Label(frame, text="可選既有科目或輸入新科目。年份可填民國、西元或留空。").grid(
            row=3, columnspan=2, sticky="w")
        return self.subject_input

    def validate(self):
        try:
            subject = normalize_subject(self.subject_input.get())
            if not subject:
                raise ValueError("請填寫科目。")
            year = self.year_input.get().strip()
            self.result = subject, parse_year(year) if year else None
        except ValueError as exc:
            messagebox.showerror("無法儲存分類", str(exc), parent=self)
            return False
        return True


class App:
    def __init__(self, root):
        self.root = root
        root.title("國考刷題助手")
        root.geometry("1020x740")
        root.minsize(760, 580)
        root.option_add("*Font", ("Microsoft JhengHei UI", 11))
        self.db = QuestionBank(ROOT / "題庫.sqlite3")
        tk.Label(root, text="國考刷題助手", bg="#183351", fg="white", anchor="w",
                 padx=24, pady=13, font=("Microsoft JhengHei UI", 20,"bold")).pack(fill="x")
        menu = tk.Menu(root)
        settings = tk.Menu(menu, tearoff=False)
        settings.add_command(label="初始化所有資料…", command=self.reset_data)
        menu.add_cascade(label="設定", menu=settings)
        root.config(menu=menu)
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=16, pady=12)
        self.bank, self.quiz, self.history = [ttk.Frame(tabs, padding=10) for _ in range(3)]
        for frame, name in zip((self.bank,self.quiz,self.history),("題庫與校對","練習","作答紀錄")):
            tabs.add(frame,text=name)
        self.originals = OriginalFiles(tabs, ROOT)
        tabs.insert(1, self.originals, text="已下載或匯入的檔案")
        bar = self.bar(self.bank)
        self.button(bar,"開啟試題", self.open_paper)
        self.button(bar,"下載官方考題", lambda: DownloadWindow(self, ROOT/"官方考題"))
        self.button(bar,"配對答案檔",self.import_key)
        self.button(bar,"儲存題庫",self.save)
        self.button(bar,"載入範例",self.load_sample,side="right")
        self.paper = tk.StringVar()
        self.paper_codes = {}
        line = self.bar(self.bank)
        ttk.Label(line,text="試卷名稱（含年度及科目）").pack(side="left")
        self.selector = ttk.Combobox(line,textvariable=self.paper,width=40)
        self.selector.pack(side="left")
        self.selector.bind("<<ComboboxSelected>>",self.restore)
        self.button(line, "編輯科目與年份", self.classify_paper)
        ttk.Label(self.bank,text="可直接校對下方文字。每題保留題號、A 至 D 選項與「答案」欄。").pack(anchor="w")
        self.editor = self.area(self.bank)
        self.status = tk.StringVar(value="請開啟 PDF 或載入範例。")
        ttk.Label(self.bank,textvariable=self.status).pack(anchor="w")
        self.records = HistoryPanel(self.history, self.db, self.replace)
        self.practice = PracticePanel(self.quiz, self.db, self.replace, self.refresh)
        tabs.bind("<<NotebookTabChanged>>", self.show_records, add="+")
        self.refresh()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def bar(self,frame):
        bar = ttk.Frame(frame)
        bar.pack(fill="x",pady=5)
        return bar

    def button(self,bar,label,fn,side="left"):
        def run():
            try:
                fn()
            except Exception as exc:
                messagebox.showerror("操作未完成",str(exc))
        ttk.Button(bar,text=label,command=run).pack(side=side,padx=3)

    def area(self,parent):
        widget = ScrolledText(parent,wrap="word",padx=12,pady=10,spacing3=4,undo=True)
        widget.pack(fill="both",expand=True)
        return widget

    def replace(self,widget,text,editable=False,image_scale=1.0):
        widget.configure(state="normal")
        widget.delete("1.0","end")
        widget.insert("1.0",text)
        widget.original_photos = []
        for match in reversed(list(MARKER.finditer(text))):
            from PIL import Image, ImageTk
            try:
                with Image.open(image_path(match)) as original:
                    preview = original.copy()
            except (OSError, Image.DecompressionBombError):
                index = f"1.0+{match.end()}c"
                label = ttk.Label(widget, text=f"第 {match[2]} 題截圖無法讀取，請重新匯入原卷。")
                widget.window_create(index, window=label)
                widget.tag_add("image_reference", f"1.0+{match.start()}c", index)
                widget.tag_configure("image_reference", elide=True)
                continue
            ratio = min(1, max(240,widget.winfo_width()-50)/preview.width,
                        1050/preview.height) * image_scale
            preview = preview.resize((max(1,round(preview.width*ratio)),
                                      max(1,round(preview.height*ratio))),
                                     getattr(Image, "Resampling", Image).LANCZOS)
            photo = ImageTk.PhotoImage(preview)
            widget.original_photos.append(photo)
            index = f"1.0+{match.end()}c"
            widget.image_create(index,image=photo)
            widget.tag_add("image_reference",f"1.0+{match.start()}c",index)
            widget.tag_configure("image_reference",elide=True)
        if not editable:
            widget.configure(state="disabled")

    def refresh(self):
        self.selector["values"] = self.db.papers()
        self.practice.refresh_papers(self.paper.get())
        self.show_records()

    def show_records(self, event=None):
        if self.history.master.select() == str(self.history):
            self.records.refresh()

    def render_rows(self,rows):
        blocks = []
        for n,stem,*rest in rows:
            if MARKER.fullmatch(stem):
                blocks.append(f"{n}. {stem}\n答案：{rest[-1]}")
                continue
            blocks.append(f"{n}. {stem}\n" + "\n".join(f"({c}) {v}" for c,v in zip(LETTERS,rest)) + "\n答案：" + rest[-1])
        self.replace(self.editor,"\n\n".join(blocks),True)
        self.status.set(f"共 {len(rows)} 題，{sum(not r[-1] for r in rows)} 題待補答案。")

    def rows(self):
        text = self.editor.get("1.0","end")
        blocks = re.split(r"(?m)(?=^\d+[.]\s)",text)
        rows = []
        for block in filter(str.strip,blocks):
            body,sep,key = block.rpartition("答案：")
            parsed = parse(body)
            if len(parsed) == 1 and MARKER.fullmatch(parsed[0][1]):
                parsed[0][2:6] = ["見原卷圖"] * 4
            if not sep or len(parsed)!=1 or not all(parsed[0][1:6]):
                raise ValueError("請確認每題有題號、題幹、四個選項與答案欄。")
            key = key.strip().upper()
            if key and key != "送分" and not re.fullmatch(r"[ABCD](?:/[ABCD])*",key):
                raise ValueError("答案請填單一 A、B、C、D 或留白。")
            rows.append(parsed[0][:-1]+[key])
        if not rows or len({r[0] for r in rows})!=len(rows):
            raise ValueError("請確認題庫有題目且題號唯一。")
        return rows

    def open_paper(self):
        path=filedialog.askopenfilename(filetypes=[("試題檔","*.pdf *.txt")])
        if path:
            self.load(path,Path(path).stem)

    def load_sample(self):
        keys = answer_map(read_file(ROOT / "sample_answers.txt"))
        self.load(ROOT / "sample.txt", "範例｜115年高考三級 財稅行政 稅務法規", keys)

    def load(self,path,name,keys=None):
        by_name = re.fullmatch(r"\d+_ANS\d+", Path(path).stem, re.I)
        try:
            source = read_file(path)
        except Exception:
            if keys is None:
                save_original(ROOT, path, "答案" if by_name else "試題")
            raise
        header = re.search(r"測驗式試題(標準|更正)答案", source)
        if keys is None:
            kind = "更正答案" if "標準答案更正" in source else (header[1] + "答案" if header else ("答案" if by_name else "試題"))
            save_original(ROOT, path, kind)
        if header or by_name or "測驗題標準答案更正" in source:
            self.apply_key(source, Path(path).stem)
            return
        skipped = []
        rows=read_questions(path, source, skipped)
        if not rows:
            raise ValueError("未找到可辨識的單選題。請使用含文字的 PDF 或 UTF-8 文字檔。")
        if keys is not None:
            if {row[0] for row in rows} != keys.keys():
                raise ValueError("內建試題與答案範例的題號不一致。")
            for row in rows:
                row[-1] = keys[row[0]]
        self.paper.set(name)
        self.paper_codes[name] = paper_code(source, name)
        self.render_rows(rows)

        if skipped:
            messagebox.showwarning("部分題目未匯入", "圖表、題號或選項需核對，已略過題號：" +
                                   "、".join(map(str, sorted(set(skipped)))) + "。請查看原始檔。")

    def import_key(self):
        path=filedialog.askopenfilename(filetypes=[("答案檔","*.pdf *.txt")])
        if path:
            try:
                source = read_file(path)
            except Exception:
                save_original(ROOT, path, "答案")
                raise
            header = re.search(r"測驗式試題(標準|更正)答案", source)
            save_original(ROOT, path, header[1] + "答案" if header else "答案")
            self.apply_key(source, Path(path).stem)

    def apply_key(self, source, filename):
        if not self.editor.get("1.0", "end").strip():
            raise ValueError("請先開啟試題，再選取這份答案檔。")
        name = self.paper.get().strip()
        question_code = self.paper_codes.get(name) or paper_code("", name)
        answer_code = paper_code(source, filename, answer=True)
        if question_code and answer_code and question_code != answer_code:
            raise ValueError(f"代號不同：試題 {question_code}，答案表 {answer_code}。請選擇對應的答案檔。")
        keys = answer_map(source)
        rows = self.rows()
        matched = {r[0] for r in rows} & keys.keys()
        if not matched:
            raise ValueError("未配對到答案。可用文字檔，每行例如 1 A。")
        for row in rows:
            if row[0] in matched:
                row[-1] = keys[row[0]]
        self.render_rows(rows)
        self.status.set(f"已配對 {len(matched)}／{len(rows)} 題。請按「儲存題庫」。")

    def save(self):
        paper=self.paper.get().strip()
        if not paper:
            raise ValueError("請輸入試卷名稱。")
        rows=self.rows()
        self.db.save(paper,rows)
        self.paper.set(paper)
        self.refresh()
        self.status.set(f"已儲存 {len(rows)} 題，可切換到「練習」。")

    def restore(self,event=None):
        self.render_rows(self.db.load(self.paper.get()))

    def classify_paper(self):
        paper = self.paper.get().strip()
        catalog = self.db.catalog()
        if paper not in catalog:
            raise ValueError("請先選擇已儲存的試卷。")
        subject, year = catalog[paper]
        result = ClassificationDialog(self.root, paper, subject, year,
                                      sorted({name for name, _ in catalog.values()})).result
        if result is not None:
            self.db.classify(paper, *result)
            self.refresh()
            self.status.set("已更新練習分類。")

    def reset_data(self):
        from tempfile import mkdtemp
        if not messagebox.askyesno(
                "初始化所有資料",
                "將重設題庫、作答紀錄、練習進度、官方考題、匯入副本及試題截圖。"
                "舊資料會移到程式旁的備份資料夾，未儲存的編輯將捨棄。確定後程式會關閉。",
                default="no", parent=self.root):
            return
        moved = []
        backup = None
        try:
            backup = Path(mkdtemp(prefix="初始化備份-", dir=ROOT))
            self.db.db.close()
            for name in ("題庫.sqlite3", "題庫.sqlite3-wal", "題庫.sqlite3-shm",
                         "題庫.sqlite3-journal", "官方考題", "匯入原檔", "試題截圖"):
                source = ROOT / name
                if source.exists():
                    source.rename(backup / name)
                    moved.append(name)
        except OSError as exc:
            try:
                for name in reversed(moved):
                    (backup / name).rename(ROOT / name)
            except OSError as rollback:
                exc = rollback
            messagebox.showerror("初始化未完成", f"{exc}\n備份位置：{backup}", parent=self.root)
        else:
            messagebox.showinfo("初始化完成", f"下次開啟即為全新狀態。\n備份位置：{backup}", parent=self.root)
        self.root.destroy()

    def close(self):
        try:
            self.practice.close()
        except Exception as exc:
            if not messagebox.askyesno("無法保存練習", str(exc) + "\n最新進度尚未保存，仍要關閉嗎？"):
                return
        self.db.db.close()
        self.root.destroy()
