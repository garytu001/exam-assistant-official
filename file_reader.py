from pathlib import Path

def read_file(path):
    if Path(path).suffix.lower() == ".pdf":
        from pypdf import PdfReader
        return "\n".join(page.extract_text(extraction_mode="layout") or "" for page in PdfReader(path).pages)
    return Path(path).read_text(encoding="utf-8-sig")
