"""保存手動匯入的原檔，列出官方下載與匯入的檔案。"""
import hashlib
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from tkinter import messagebox, ttk


def save_original(root, path, kind):
    path = Path(path)
    if path.suffix.lower() not in {".pdf", ".txt"}:
        raise ValueError("請選擇 PDF 或 TXT 檔案。")
    data = path.read_bytes()
    folder = root / "匯入原檔" / kind / hashlib.sha256(data).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / path.name
    if not target.exists():
        with NamedTemporaryFile(dir=folder, delete=False) as stream:
            temporary = Path(stream.name)
        try:
            temporary.write_bytes(data)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    else:
        os.utime(target, None)
    return target


def downloads_folder():
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                value, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
                return Path(os.path.expandvars(value))
        except FileNotFoundError:
            pass
    return Path.home() / "Downloads"


def copy_to_downloads(source, folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    index = 1
    with source.open("rb") as reader:
        while True:
            try:
                writer = target.open("xb")
                break
            except FileExistsError:
                target = folder / f"{Path(name).stem} ({index}){source.suffix}"
                index += 1
        try:
            with writer:
                shutil.copyfileobj(reader, writer)
        except OSError:
            target.unlink(missing_ok=True)
            raise
    return target


SORT_MODES = ("載入時間（新到舊）", "載入時間（舊到新）", "試題年份（舊到新）", "試題年份（新到舊）")


def exam_year(name):
    match = re.search(r"(?<!\d)(\d{2,4})\s*年", name) or re.match(r"^(\d{2,3})\d{3}_", name)
    if match:
        year = int(match[1])
        return year - 1911 if year >= 1912 else year


class OriginalFiles(ttk.Frame):
    def __init__(self, tabs, root):
        super().__init__(tabs, padding=10)
        self.root_folder = root
        bar = ttk.Frame(self)
        bar.pack(anchor="w", pady=5)
        for label, action in (("開啟原始檔", self.open_selected), ("存到下載資料夾", self.download_selected),
                              ("刪除所選檔案", self.delete_selected)):
            ttk.Button(bar, text=label, command=action).pack(side="left", padx=(0, 5))
        ttk.Label(bar, text="排序").pack(side="left", padx=(12, 4))
        self.sort_box = ttk.Combobox(bar, values=SORT_MODES, state="readonly", width=19)
        self.sort_box.current(0)
        self.sort_box.pack(side="left")
        self.sort_box.bind("<<ComboboxSelected>>", lambda event: self.refresh())
        panel = ttk.Frame(self)
        panel.pack(fill="both", expand=True)
        self.listing = ttk.Treeview(panel, columns=("source", "kind", "paper", "name", "time"),
                                    show="headings", selectmode="browse")
        for column, title, width in zip(self.listing["columns"],
                                        ("來源", "類型", "試卷／科目", "原始檔名", "下載／匯入時間"),
                                        (75, 80, 300, 175, 165)):
            self.listing.heading(column, text=title)
            self.listing.column(column, width=width, minwidth=65)
        scroll = ttk.Scrollbar(panel, command=self.listing.yview)
        self.listing.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.listing.pack(fill="both", expand=True)
        self.listing.bind("<Double-1>", self.double_click)
        self.listing.bind("<Return>", lambda event: self.open_selected())
        tabs.bind("<<NotebookTabChanged>>", lambda event: self.refresh()
                  if tabs.select() == str(self) else None, add="+")

    def refresh(self):
        listing = self.listing
        selected = listing.selection()
        listing.delete(*listing.get_children())
        official = self.root_folder / "官方考題"
        imported = self.root_folder / "匯入原檔"
        records = []
        mode = self.sort_box.current()
        for directory, pattern in ((official, "*/*.pdf"), (imported, "*/*/*")):
            for path in directory.glob(pattern):
                if not path.is_file() or path.suffix.lower() not in {".pdf", ".txt"}:
                    continue
                try:
                    stamp = path.stat().st_mtime
                except FileNotFoundError:
                    continue
                if directory == official:
                    paper = path.parent.name
                    values = ("官方下載", path.stem, paper, path.name)
                else:
                    paper = path.stem
                    values = ("手動匯入", path.parent.parent.name, "—", path.name)
                year = exam_year(paper)
                if mode < 2:
                    key = (-stamp if mode == 0 else stamp,)
                else:
                    key = (year is None, (year or 0) * (1 if mode == 2 else -1), -stamp)
                time = datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S")
                records.append((key, str(path), (*values, time)))
        for _, item, values in sorted(records):
            listing.insert("", "end", iid=item, values=values)
        if selected and listing.exists(selected[0]):
            listing.selection_set(selected[0])
            listing.see(selected[0])

    def double_click(self, event):
        row = self.listing.identify_row(event.y)
        if row:
            self.listing.selection_set(row)
            self.open_selected()

    def open_selected(self):
        selected = self.listing.selection()
        if selected:
            try:
                os.startfile(selected[0])
            except OSError as exc:
                messagebox.showerror("無法開啟原始檔", str(exc), parent=self)

    def selected_file(self):
        selected = self.listing.selection()
        if not selected:
            messagebox.showinfo("原始檔", "請先選取一個檔案。", parent=self)
            return
        path = Path(selected[0])
        if (path.suffix.lower() in {".pdf", ".txt"} and path.is_file() and
                any(self.root_folder.resolve() / name in path.resolve().parents
                    for name in ("官方考題", "匯入原檔"))):
            return path
        self.refresh()
        messagebox.showerror("無法使用原始檔", "檔案已移動或不在程式的原檔資料夾內。", parent=self)

    def download_selected(self):
        path = self.selected_file()
        if path:
            name = path.name
            if path.parent.parent == self.root_folder / "官方考題":
                name = f"{path.parent.name} {name}"
            try:
                target = copy_to_downloads(path, downloads_folder(), name)
            except OSError as exc:
                messagebox.showerror("無法儲存", str(exc), parent=self)
                return
            messagebox.showinfo("已存到下載資料夾", str(target), parent=self)

    def delete_selected(self):
        path = self.selected_file()
        if path and messagebox.askyesno("刪除所選檔案",
                f"確定刪除這份原檔副本？\n{path.relative_to(self.root_folder)}\n\n已儲存的題目與作答紀錄會保留。", parent=self):
            try:
                path.unlink()
            except OSError as exc:
                messagebox.showerror("無法刪除", str(exc), parent=self)
            self.refresh()
