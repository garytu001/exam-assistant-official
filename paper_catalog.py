"""從舊卷名推定分類，並統一科目與年度的顯示方式。"""
import re
import unicodedata

ALL_YEARS = "全部年份"
UNKNOWN_YEAR = "未標年份"


def normalize_subject(subject):
    label = " ".join(unicodedata.normalize("NFKC", subject).split())
    label = re.sub(r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])", "", label)
    # 舊卷的括號有時只是在展開同一科目的官方名稱。
    common = re.fullmatch(r"(法學知識與英文)\((?:包括)?中華民國憲法[、,]法學緒論[、,]英文\)", label)
    return common[1] if common else label


def parse_year(text):
    value = unicodedata.normalize("NFKC", str(text)).strip()
    if not re.fullmatch(r"[0-9]{1,4}", value):
        raise ValueError("年份請輸入民國年（例如 115）或西元年（例如 2026）。")
    year = int(value)
    if 1912 <= year <= 2909:
        return year - 1911
    if 1 <= year <= 998:
        return year
    raise ValueError("年份請輸入有效的民國年或西元年。")


def infer_classification(paper):
    name = unicodedata.normalize("NFKC", paper).strip()
    match = re.match(r"^(?:(?:民國|西元)\s*)?(\d{2,4})(?=\s*(?:年|[-_ ]))\s*(?:年\s*)?[-_ ]*", name)
    year = None
    if match:
        try:
            year = parse_year(match[1])
        except ValueError:
            pass
        else:
            name = name[match.end():].strip()
    name = re.sub(r"^(?:高考三級|普通考試|普考)\s*[-_ ]*", "", name)
    name = re.sub(r"^財稅行政\s*[-_ ]*", "", name)
    return normalize_subject(name or paper), year


def year_label(year):
    return f"民國 {year} 年" if year is not None else UNKNOWN_YEAR
