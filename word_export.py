import json
from question_parser import LETTERS

def export_word(path, sheet, mode):
    from docx import Document
    doc=Document()
    doc.add_heading("國考刷題練習",0)
    for i,(_,n,s,o,k,_) in enumerate(sheet,1):
        if mode!=2:
            table = None
            for line in f"{i}. {s}".splitlines():
                if line.startswith("│") and line.endswith("│"):
                    cells = [v.strip() for v in line[1:-1].split("│")]
                    if table is None or len(table.columns) != len(cells):
                        table = doc.add_table(rows=0, cols=len(cells))
                        table.style = "Table Grid"
                    for cell, value in zip(table.add_row().cells, cells):
                        cell.text = value
                else:
                    table = None
                    doc.add_paragraph(line)
            for c,v in zip(LETTERS,json.loads(o)):
                doc.add_paragraph(f"{c}. {v}")
        if mode!=1:
            detail="　"+json.loads(o)[LETTERS.index(k)] if k and mode==3 else ""
            doc.add_paragraph(f"{i}. 答案　{k or '待補'}{detail}")
    doc.save(path)
