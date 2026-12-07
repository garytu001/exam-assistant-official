"""保存手動匯入的原檔，列出官方下載與匯入的檔案。"""
import hashlib
import os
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
    return target


class OriginalFiles(ttk.Frame):
    def __init__(self, tabs, root):
        super().__init__(tabs, padding=10)
        self.root_folder = root
        ttk.Button(self, text="開啟原始檔", command=self.open_selected).pack(anchor="w", pady=5)
        panel = ttk.Frame(self)
        panel.pack(fill="both", expand=True)
        self.listing = ttk.Treeview(panel, columns=("source", "kind", "paper", "name"),
                                    show="headings", selectmode="browse")
        for column, title, width in zip(self.listing["columns"],
                                        ("來源", "類型", "試卷／科目", "原始檔名"),
                                        (90, 90, 300, 225)):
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
        listing.delete(*listing.get_children())
        official = self.root_folder / "官方考題"
        for path in sorted(official.glob("*/*.pdf")):
            listing.insert("", "end", iid=str(path), values=(
                "官方下載", path.stem, path.parent.name, path.name))
        imported = self.root_folder / "匯入原檔"
        for path in sorted(imported.glob("*/*/*")):
            if path.is_file() and path.suffix.lower() in {".pdf", ".txt"}:
                listing.insert("", "end", iid=str(path), values=(
                    "手動匯入", path.parent.parent.name, "—", path.name))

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
