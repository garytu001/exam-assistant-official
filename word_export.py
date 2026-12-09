from paper_images import MARKER, image_path
import json
from question_parser import LETTERS

def export_word(path, sheet, mode, *, sources=None):
    from docx import Document
    doc=Document()
    doc.add_heading("國考刷題練習",0)
    for i,(qid,n,s,o,k,_) in enumerate(sheet,1):
        if mode!=2:
            table = None
            for line in f"{i}. {s}".splitlines():
                match = MARKER.search(line)
                if match:
                    from docx.shared import Inches
                    doc.add_paragraph(f"{i}.")
                    doc.add_picture(str(image_path(match)), width=Inches(6))
                elif line.startswith("│") and line.endswith("│"):
                    cells = [v.strip() for v in line[1:-1].split("│")]
                    if table is None or len(table.columns) != len(cells):
                        table = doc.add_table(rows=0, cols=len(cells))
                        table.style = "Table Grid"
                    for cell, value in zip(table.add_row().cells, cells):
                        cell.text = value
                else:
                    table = None
                    doc.add_paragraph(line)
            for c,v in zip(LETTERS, [] if MARKER.search(s) else json.loads(o)):
                doc.add_paragraph(f"{c}. {v}")
        if mode!=1:
            detail="　"+json.loads(o)[LETTERS.index(k)] if k in list(LETTERS) and mode==3 and not MARKER.search(s) else ""
            doc.add_paragraph(f"{i}. 答案　{k or '待補'}{detail}")
        if sources and qid in sources:
            doc.add_paragraph(f"原卷：{sources[qid]}　第 {n} 題")
    doc.save(path)
