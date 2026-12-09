"""練習抽題、評分與可恢復的作答狀態（不依賴視窗）。"""
from dataclasses import dataclass, field
import json
import math
import random

MODES = ("隨機出題", "針對性出題", "只出錯題", "未練習題", "依原卷順序")
FILTERS = ("全部", "未答", "已標記", "答錯", "答對", "待補答案")


def is_correct(choice, key):
    """None 表示待補答案；送分與多個可接受答案沿用題庫規則。"""
    if not key:
        return None
    return key == "送分" or bool(choice and choice in key.split("/"))


def select_questions(pool, mode, count, stats=None, *, original_order=None):
    if type(count) is not int or count < 1:
        raise ValueError("題數請輸入正整數。")
    if mode not in MODES:
        raise ValueError("請選擇有效的出題模式。")
    candidates = list(pool)
    stats = stats or {}
    if mode == "只出錯題":
        candidates = [r for r in candidates if stats.get(r[0], {}).get("last_wrong", bool(r[-1]))]
    elif mode == "未練習題":
        candidates = [r for r in candidates if not stats.get(r[0], {}).get("attempts", 0)]
    if not candidates:
        raise ValueError("目前沒有符合條件的題目，請調整科目、年份或出題方式。")
    if mode == "依原卷順序":
        return sorted(candidates, key=original_order or (lambda r: r[1]))[:count]
    random.shuffle(candidates)
    if mode == "針對性出題":
        def priority(row):
            data = stats.get(row[0], {})
            errors = data.get("errors", row[-1])
            attempts = data.get("graded", errors)
            return (data.get("last_wrong", bool(errors)), errors / max(1, attempts), errors)
        candidates.sort(key=priority, reverse=True)
    return candidates[:count]


def format_time(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes:02d}:{seconds:02d}"


@dataclass
class PracticeSession:
    paper: str
    mode: str
    sheet: list
    choices: list = field(default_factory=list)
    marked: set = field(default_factory=set)
    index: int = 0
    elapsed: float = 0
    finished: bool = False
    subject: str = ""
    year_filter: str = ""
    sources: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.choices:
            self.choices = [""] * len(self.sheet)

    def status(self, index):
        if not self.finished:
            return "已答" if self.choices[index] else "未答"
        result = is_correct(self.choices[index], self.sheet[index][4])
        return "待補答案" if result is None else "答對" if result else "答錯"

    def indices(self, view="全部"):
        return [i for i in range(len(self.sheet)) if
                view == "全部" or (view == "已標記" and i in self.marked) or
                (view == "未答" and not self.choices[i]) or
                (view in ("答錯", "答對", "待補答案") and self.finished and self.status(i) == view)]

    def summary(self):
        results = [is_correct(c, r[4]) for r, c in zip(self.sheet, self.choices)]
        graded = sum(result is not None for result in results)
        correct = sum(result is True for result in results)
        return {"total": len(self.sheet), "answered": sum(bool(c) for c in self.choices),
                "correct": correct, "wrong": sum(result is False for result in results),
                "graded": graded, "pending": len(self.sheet) - graded,
                "score": correct / graded * 100 if graded else None}

    def to_payload(self):
        return {"version": 1, "paper": self.paper, "mode": self.mode, "sheet": self.sheet,
                "choices": self.choices, "marked": sorted(self.marked),
                "index": self.index, "elapsed": self.elapsed, "subject": self.subject,
                "year_filter": self.year_filter, "sources": {str(qid): paper for qid, paper in self.sources.items()}}

    @classmethod
    def from_payload(cls, data):
        """驗證草稿，避免損毀檔案使啟動失敗或錯置作答。"""
        def require(condition):
            if not condition:
                raise ValueError("Invalid draft")

        try:
            sheet, choices = data["sheet"], data["choices"]
            require(data["version"] == 1 and isinstance(data["paper"], str) and data["paper"])
            require(data["mode"] in MODES and isinstance(sheet, list) and sheet)
            require(isinstance(choices, list) and len(choices) == len(sheet)
                    and all(c in ("", "A", "B", "C", "D") for c in choices))
            require(all(len(r) == 6 and type(r[0]) is int and type(r[1]) is int
                       and all(isinstance(r[j], str) for j in (2, 3, 4)) for r in sheet))
            require(len({r[0] for r in sheet}) == len(sheet))
            for row in sheet:
                options = json.loads(row[3])
                require(isinstance(options, list) and len(options) == 4
                        and all(isinstance(option, str) for option in options))
            require(type(data["index"]) is int and 0 <= data["index"] < len(sheet))
            require(isinstance(data["marked"], list)
                    and all(type(i) is int and 0 <= i < len(sheet) for i in data["marked"]))
            require(isinstance(data["elapsed"], (int, float)) and math.isfinite(data["elapsed"]) and data["elapsed"] >= 0)
            subject, year_filter = data.get("subject", ""), data.get("year_filter", "")
            sources = data.get("sources", {})
            require(isinstance(subject, str) and isinstance(year_filter, str) and isinstance(sources, dict))
            require(all(isinstance(paper, str) and paper for paper in sources.values()))
            sources = {int(qid): paper for qid, paper in sources.items()}
            require(not sources or sources.keys() == {row[0] for row in sheet})
            return cls(data["paper"], data["mode"], sheet, choices, set(data["marked"]),
                       data["index"], data["elapsed"], subject=subject, year_filter=year_filter, sources=sources)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("儲存的練習進度無法讀取，請重新開始練習。") from exc
