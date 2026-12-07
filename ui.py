import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from database import QuestionBank
from official_ui import DownloadWindow
from original_files import OriginalFiles, save_original
from practice import select_questions
from file_reader import read_file
from question_parser import parse, answer_map, paper_code, LETTERS
from word_export import export_word
import json
import re

ROOT = Path(__file__).resolve().parent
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
        self.button(bar,"載入範例", self.load_sample)
        self.button(bar,"配對答案檔",self.import_key)
        self.button(bar,"儲存題庫",self.save)
        self.paper = tk.StringVar()
        self.paper_codes = {}
        line = self.bar(self.bank)
        ttk.Label(line,text="試卷名稱（含年度及科目）").pack(side="left")
        self.selector = ttk.Combobox(line,textvariable=self.paper,width=40)
        self.selector.pack(side="left")
        self.selector.bind("<<ComboboxSelected>>",self.restore)
        ttk.Label(self.bank,text="可直接校對下方文字。每題保留題號、A 至 D 選項與「答案」欄。").pack(anchor="w")
        self.editor = self.area(self.bank)
        self.status = tk.StringVar(value="請開啟 PDF 或載入範例。")
        ttk.Label(self.bank,textvariable=self.status).pack(anchor="w")
        bar = self.bar(self.quiz)
        self.mode = tk.StringVar(value="隨機出題")
        ttk.Combobox(bar,textvariable=self.mode,values=["隨機出題","針對性出題","只出錯題"],state="readonly",width=12).pack(side="left")
        ttk.Label(bar,text=" 題數 ").pack(side="left")
        self.count = tk.StringVar(value="10")
        ttk.Entry(bar,textvariable=self.count,width=4).pack(side="left")
        self.button(bar,"開始練習",self.start)
        self.button(bar,"匯出 Word",self.export)
        self.title = ttk.Label(self.quiz,text="請先儲存或選擇一份試卷。")
        self.title.pack(anchor="w",pady=8)
        self.sheet = []
        self.finished = True
        self.pick = tk.StringVar()
        bar = self.bar(self.quiz)
        ttk.Label(bar, text="你的答案").pack(side="left", padx=(0, 6))
        for c in LETTERS:
            ttk.Radiobutton(bar,text=c,value=c,variable=self.pick,command=self.choose).pack(side="left",padx=8)
        self.button(bar,"上一題",lambda:self.move(-1))
        self.button(bar,"下一題",lambda:self.move(1))
        self.button(bar,"交卷",self.submit)
        self.display = self.area(self.quiz)
        self.display.configure(state="disabled")
        self.logs = self.area(self.history)
        self.refresh()

    def bar(self,frame):
        bar = ttk.Frame(frame)
        bar.pack(fill="x",pady=5)
        return bar

    def button(self,bar,label,fn):
        def run():
            try:
                fn()
            except Exception as exc:
                messagebox.showerror("操作未完成",str(exc))
        ttk.Button(bar,text=label,command=run).pack(side="left",padx=3)

    def area(self,parent):
        widget = ScrolledText(parent,wrap="word",padx=12,pady=10,spacing3=4,undo=True)
        widget.pack(fill="both",expand=True)
        return widget

    def replace(self,widget,text,editable=False):
        widget.configure(state="normal")
        widget.delete("1.0","end")
        widget.insert("1.0",text)
        if not editable:
            widget.configure(state="disabled")

    def refresh(self):
        self.selector["values"] = self.db.papers()
        records = self.db.history()
        self.replace(self.logs,"\n".join(f"{t}　{p}　第{n}題　作答 {c or '未答'}　答案 {k or '待補'}" for t,p,n,c,k in records) or "尚無作答紀錄。")

    def render_rows(self,rows):
        blocks = []
        for n,stem,*rest in rows:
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
            if not sep or len(parsed)!=1 or not all(parsed[0][1:6]):
                raise ValueError("請確認每題有題號、題幹、四個選項與答案欄。")
            key = key.strip().upper()
            if key and key not in list(LETTERS):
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
        self.load(ROOT / "sample.txt", "115年高考三級 財稅行政 稅務法規", keys)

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
            kind = header[1] + "答案" if header else ("答案" if by_name else "試題")
            save_original(ROOT, path, kind)
        if header or by_name:
            self.apply_key(source, Path(path).stem)
            return
        skipped = []
        rows=parse(source, skipped)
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

    def start(self):
        count=int(self.count.get())
        if count<1:
            raise ValueError("題數須為正整數。")
        selected = select_questions(self.db.pool(self.paper.get()),self.mode.get(),count)
        if not self.finished and not messagebox.askyesno("重新開始","要放棄本次尚未提交的作答嗎？"):
            return
        self.sheet = selected
        self.choices=[""]*len(self.sheet)
        self.index=0
        self.finished=False
        self.show()

    def show(self):
        _,n,s,opts,k,_=self.sheet[self.index]
        self.title.configure(text=f"{self.index+1} / {len(self.sheet)}　｜　原卷第 {n} 題")
        body=s+"\n\n"+"\n\n".join(f"{c}.　{v}" for c,v in zip(LETTERS,json.loads(opts)))
        if self.finished:
            body+=f"\n\n你的答案　{self.choices[self.index] or '未答'}　　 正確答案　{k or '待補'}"
        self.replace(self.display,body)
        self.pick.set(self.choices[self.index])

    def choose(self):
        if self.sheet and not self.finished:
            self.choices[self.index]=self.pick.get()
        elif self.sheet:
            self.show()

    def move(self,delta):
        if self.sheet:
            self.index=max(0,min(len(self.sheet)-1,self.index+delta))
            self.show()

    def submit(self):
        if not self.sheet or self.finished:
            return
        if "" in self.choices and not messagebox.askyesno("尚有未答題","確定交卷嗎？"):
            return
        self.db.record(self.sheet,self.choices)
        self.finished=True
        graded=[c==r[4] for r,c in zip(self.sheet,self.choices) if r[4]]
        self.show()
        self.refresh()
        messagebox.showinfo("作答結果",f"已知答案 {len(graded)} 題，答對 {sum(graded)} 題，待補答案 {len(self.sheet)-len(graded)} 題。")

    def export(self):
        if not self.sheet:
            raise ValueError("請先開始一份練習。")
        mode=simpledialog.askinteger("Word 匯出","1　空白考卷\n2　簡答表\n3　題目與完整答案",minvalue=1,maxvalue=3)
        if not mode:
            return
        path=filedialog.asksaveasfilename(defaultextension=".docx",filetypes=[("Word","*.docx")])
        if path:
            export_word(path,self.sheet,mode)
