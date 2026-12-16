"""從考選部年度高普考目錄讀取試卷並保存官方 PDF。"""
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copy2
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import re

HOST = "wwwq.moex.gov.tw"
BASE = f"https://{HOST}/exam/"
YEARS = {
    115: "115080", 114: "114080", 113: "113080", 112: "112090",
    111: "111090", 110: "110090", 109: "109090", 108: "108090",
    107: "107090", 106: "106090", 105: "105080", 104: "104080",
    103: "103080", 102: "102090", 101: "101090", 100: "100120",
}
GROUP = "財稅行政"


def official(url):
    if urlsplit(url).netloc.lower() != HOST or urlsplit(url).scheme != "https":
        raise ValueError("下載連結超出考選部官方網站。")
    return url


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, official(newurl))


def fetch(url):
    request = Request(official(url), headers={"User-Agent": "ExamPractice/1.0"})
    with build_opener(Redirect()).open(request, timeout=25) as response:
        return response.read()


class Catalogue(HTMLParser):
    def __init__(self):
        super().__init__()
        self.group = ""
        self.label = ""
        self.entries = {}
        self.in_anchor = False

    def handle_data(self, data):
        label = data.strip()
        if not label or self.in_anchor:
            return
        if re.match(r"^(高考三級|普通考試)\s*[_＿]", label):
            exam, group = re.split(r"\s*[_＿]\s*", label, maxsplit=1)
            self.group = (exam, GROUP) if group == GROUP else None
            self.label = ""
        elif label not in ("試題", "答案", "更正答案"):
            self.label = label

    def handle_endtag(self, tag):
        if tag == "a":
            self.in_anchor = False

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        self.in_anchor = True
        url = urljoin(BASE, dict(attrs).get("href") or "")
        parts = urlsplit(url)
        if parts.path.lower() != "/exam/whandexamqanda_file.ashx" or not self.group:
            return
        query = parse_qs(parts.query)
        kind = query.get("t", [""])[0]
        if self.label and kind in ("Q", "S", "M"):
            key = (*self.group, self.label)
            self.entries.setdefault(key, {})[kind] = official(url)


def catalogue(year):
    url = BASE + f"wFrmExamQandASearch.aspx?e={YEARS[year]}&y={year+1911}"
    page = fetch(url)
    try:
        html = page.decode("utf-8-sig")
    except UnicodeDecodeError:
        html = page.decode("cp950")
    if f"{year}年公務人員高等考試三級考試暨普通考試" not in html:
        raise ValueError(f"官方頁面未列出 {year} 年高普考，請稍後更新目錄。")
    parser = Catalogue()
    parser.feed(html)
    entries = {k: v for k, v in parser.entries.items() if "Q" in v}
    if not entries:
        raise ValueError(f"未讀到 {year} 年財稅行政的試題，請稍後重試。")
    return entries


def download(folder, links):
    from pypdf import PdfReader
    folder.mkdir(parents=True, exist_ok=True)
    paths = {}
    with TemporaryDirectory(dir=folder) as temporary:
        stage = Path(temporary)
        for kind, label in (("Q", "試題"), ("S", "標準答案"), ("M", "更正答案")):
            if kind not in links:
                continue
            data = fetch(links[kind])
            if b"%PDF-" not in data[:1024]:
                raise ValueError(f"官網傳回的{label}不是 PDF，請稍後重試。")
            path = folder / (label + ".pdf")
            (stage / kind).write_bytes(data)
            if not len(PdfReader(stage / kind).pages):
                raise ValueError(f"{label}沒有可讀取的頁面。")
            paths[kind] = path
        for kind, path in paths.items():
            if path.exists():
                copy2(path, stage / (kind + ".bak"))
        replaced = []
        try:
            for kind, path in paths.items():
                (stage / kind).replace(path)
                replaced.append(kind)
        except OSError:
            for kind in reversed(replaced):
                backup = stage / (kind + ".bak")
                if backup.exists():
                    backup.replace(paths[kind])
                else:
                    paths[kind].unlink()
            raise
    return paths
