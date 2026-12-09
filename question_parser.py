import re

LETTERS = "ABCD"
MARKS = ""


TABLE_HINT = re.compile(r"(?:下|上)[圖表]|[圖表](?:中|所示)|附[圖表]")
SECTION = r"乙\s*[、.．]\s*測驗(?:題)?部分"
PASSAGE = re.compile(r"請\s*(?:依|根據|閱讀).*?(?:回答|作答)\s*第?\s*(\d+)\s*題?\s*(?:至|到|[-~～－])\s*第?\s*(\d+)\s*題")
FIRST_OPTION = re.compile(r"^(?:|[（(]A[）)]|A[.、．])")


def printed_number(char):
    # 舊版考選部字型用連續的私用碼表示印刷題號 1–10。
    return ord(char) - 0xe0c5 if "\ue0c6" <= char <= "\ue0cf" else None


def format_tables(text):
    lines = text.splitlines()
    start = 0
    while start < len(lines):
        end = start
        cells = []
        while end < len(lines):
            line = lines[end]
            parts = re.split(r"[ \t]{2,}", line.strip())
            if (not line.startswith((" ", "\t")) or len(parts) < 2
                    or any(mark in line for mark in MARKS)
                    or re.search(r"[。？：，]|\([A-D]\)", line)):
                break
            cells.append(parts)
            end += 1
        if len(cells) >= 2:
            width = len(cells[1])
            if (len(cells[0]) == width - 1 and
                    len(lines[start]) - len(lines[start].lstrip()) >
                    len(lines[start+1]) - len(lines[start+1].lstrip())):
                cells[0].insert(0, "")
            if all(len(row) == width for row in cells):
                lines[start:end] = ["│ " + " │ ".join(row) + " │" for row in cells]
        start = max(end, start + 1)
    return "\n".join(lines)


def parse(text, skipped=None):
    text = re.split(SECTION, text)[-1]
    text = re.sub(r"(?m)^([ \t]*)([\ue0c6-\ue0cf])", lambda m: f"{m[1]}{printed_number(m[2])}. ", text)
    text = re.sub(r"(?m)^[^\S\n]*(?:代號\s*[:：]\s*\d+|頁次\s*[:：][^\n]+|<PARSED TEXT FOR PAGE:[^\n]+)\s*$", "", text)
    # PDF 排版可能把兩位數題號緊貼中文字；縮排的金額續行則保留原文。
    text = re.sub(r"(?m)^(\d{1,3})(?=[\u3400-\u9fff「『【《〈（“])", r"\1 ", text)
    passages = {}
    section_end = len(text)
    for heading in reversed(list(PASSAGE.finditer(text))):
        first, last = map(int, heading.groups())
        if not (1 <= first <= last <= 999):
            continue
        section = text[heading.end():section_end]
        starts = list(re.finditer(rf"(?m)^[ \t]*{first}(?:[.、．][ \t]*|[ \t]+)(?=\S)", section))
        choices = [m for m in starts if FIRST_OPTION.match(section[m.end():])]
        start = choices[0] if len(choices) == 1 else starts[0] if len(starts) == 1 else None
        if start:
            end = heading.end() + start.start()
            passage = text[heading.start():end].strip()
            passages.update(dict.fromkeys(range(first, last + 1), passage))
            text = text[:heading.start()] + "\n" + text[end:]
        section_end = heading.start()
    text = format_tables(text)
    parts = re.split(r"(?m)^[ \t]*(\d{1,3})(?:[.、．][ \t]*|[ \t]+)(?=\S)", text)
    rows = []
    groups = []
    for number, block in zip(parts[1::2], parts[2::2]):
        if groups and re.match(r"(?:萬元|元|萬|日|個月|年|%)", block) and int(number) != groups[-1][0]+1:
            groups[-1][1] += "\n" + number + " " + block
        else:
            groups.append([int(number), block])
    for number, block in groups:
        # 財稅考卷的圈號①②屬於題幹，四個私用區字元才代表選項。
        for letter, mark in zip(LETTERS, MARKS):
            block = block.replace(mark, "\n(" + letter + ")")
        fields = re.split(r"(?:[(（]([A-D])[)）]|(?<!\S)([A-D])[.、．])", block)
        clean = lambda value: " ".join(value.split())
        options = dict.fromkeys(LETTERS, "")
        for a, b, value in zip(fields[1::3], fields[2::3], fields[3::3]):
            options[a or b] = clean(value)
        stem = fields[0].strip()
        if number in passages:
            stem = passages[number] + "\n" + stem
        has_table = any(line.startswith("│") for line in stem.splitlines())
        if has_table:
            stem = "\n".join(line.strip() for line in stem.splitlines() if line.strip())
        else:
            stem = clean(stem)
        if skipped is not None and (not stem or not all(options.values())
                                    or (TABLE_HINT.search(stem) and not has_table)):
            skipped.append(number)
            continue
        rows.append([int(number), stem, *options.values(), ""])
    if skipped is not None:
        duplicates = {n for n, _ in groups if sum(k == n for k, _ in groups) > 1}
        skipped.extend(sorted(duplicates))
        rows = [row for row in rows if row[0] not in duplicates]
    return rows


def answer_map(text):
    import unicodedata
    text = unicodedata.normalize("NFKC", text)
    for letter, mark in zip(LETTERS, MARKS):
        text = text.replace(mark, letter)
    count = re.search(r"單選題數\s*[:：]\s*(\d+)", text)
    limit = int(count[1]) if count else None
    result = {}
    numbers = []
    for line in text.upper().splitlines():
        line = line.strip()
        if line.startswith("題號"):
            compact = re.sub(r"\s+", "", line[2:]).strip(":")
            if compact.isdigit() and len(compact) % 2 == 0:
                pairs = [int(compact[i:i+2]) for i in range(0,len(compact),2)]
                if pairs == list(range(pairs[0], pairs[0]+len(pairs))):
                    numbers = pairs
                    continue
            official_numbers = re.findall(r"第\s*(\d+)\s*題", line)
            if official_numbers:
                numbers = [int(n) for n in official_numbers if limit is None or int(n) <= limit]
                continue
        line = re.sub(r"^(題號|答案)\s*[:：]?", "", line).strip()
        if re.fullmatch(r"\d+(?:\s+\d+)*", line):
            numbers = list(map(int, line.split()))
        elif numbers and re.fullmatch(r"[ABCD#\s]+", line):
            keys = re.findall(r"[ABCD#]", line)
            if len(keys) != len(numbers):
                raise ValueError("答案表的題號數與答案數不同，請用 TXT 逐題輸入，例如 1 A。")
            result.update((n,k) for n,k in zip(numbers,keys) if k != "#")
            numbers = []
        else:
            for n, key in re.findall(r"(?<!\d)(\d{1,3})\s*[.:、：-]?\s*([ABCD])\b", line):
                result[int(n)] = key
            numbers = []
    notes = re.split(r"備\s*註\s*:", text)[-1]
    for n, clause in re.findall(r"第\s*(\d+)\s*題([^第。；;\n]*)", notes if notes != text else ""):
        if re.search(r"一律給分|均予送分|均予給分|送分", clause) and not re.search("[ABCD]",clause):
            result[int(n)] = "送分"
        elif re.search(r"答|選", clause):
            correction = re.search(r"(?:改為|更正為|應為|答(?:案(?:為)?)?|選)\s*([ABCD](?:\s*(?:或|、|及|/)\s*[ABCD])*)", clause)
            if correction:
                result[int(n)] = "/".join(dict.fromkeys(re.findall("[ABCD]", correction[1])))
    return result


def paper_code(text, name, *, answer=False):
    if answer:
        match = re.search(r"試題代號\s*[:：]\s*(\d+)", text)
        fallback = re.search(r"_ANS(\d+)$", name, re.IGNORECASE)
    else:
        match = re.search(SECTION + r"[^\n]*代號\s*[:：]\s*(\d+)", text)
        fallback = re.fullmatch(r"\d+_\d+(?:-(\d+)|\((\d+)\))", name)
        if name == "115年高考三級 財稅行政 稅務法規":
            return "6319"
    code = match or fallback
    return next((value for value in code.groups() if value), None) if code else None
