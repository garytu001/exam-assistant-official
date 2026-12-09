"""從原卷裁出以題號定位的單選題。"""
import hashlib
from pathlib import Path
import re
import unicodedata
from tempfile import NamedTemporaryFile

from question_parser import FIRST_OPTION, PASSAGE, SECTION, parse, printed_number

ROOT = Path(__file__).resolve().parent / "試題截圖"
MARKER = re.compile(r"【原卷圖 ([0-9a-f]{64})/(\d{1,3})】")


def image_path(match):
    return ROOT / match[1] / (match[2] + ".png")


def printed_lines(words):
    """用實際印刷行還原被 PDF 切開的「類 科」、「科 目」等頁首。"""
    lines = []
    for word in sorted(words, key=lambda w: (w[1] + w[3]) / 2):
        center = (word[1] + word[3]) / 2
        if not lines or center - lines[-1][0] > 3:
            lines.append((center, []))
        lines[-1][1].append(word)
    for center, line in lines:
        label = "".join(w[4] for w in sorted(line, key=lambda w: w[0]))
        label = "".join(unicodedata.normalize("NFKC", label).split())
        yield center, line, label


def body_bounds(words, height):
    top, bottom = 0, height
    for center, line, label in printed_lines(words):
        if center < height * .32 and re.match(
            r"^(?:類科:|科目:|代號:|頁次:|考試時間:|座號:|全[一二三四五六七八九十\d]+張|"
            r"\((?:正面|背面)\)|\d{2,3}年.*考試.*試題)", label
        ):
            top = max(top, max(w[3] for w in line))
        if center > height * .65 and re.fullmatch(r"[（(]?請(?:接|翻)(?:背面|下頁|次頁)[）)]?", label):
            bottom = min(bottom, min(w[1] for w in line))
    return top, bottom


def line_boundary(ink_rows, y):
    """在題號上緣附近找橫跨整頁的空白列，以半點為單位共用切線。"""
    target = round(y * 2)
    for offset in range(9):
        for row in (target - offset, target + offset):
            if 0 <= row < len(ink_rows) and not ink_rows[row]:
                return row / 2
    return y - 1.5


def read_questions(path, source, skipped):
    rows = parse(source, skipped)
    if Path(path).suffix.lower() != ".pdf":
        return rows
    try:
        import pymupdf
    except ImportError:
        return rows
    from PIL import Image, ImageChops
    from collections import Counter, defaultdict

    by_number = {row[0]: row for row in rows}
    expected = set(by_number) | set(skipped)
    total = re.search(r"共\s*(\d{1,3})\s*題", re.split(SECTION, source)[-1])
    if total:
        expected = set(range(1, int(total[1]) + 1))
        skipped[:] = [n for n in skipped if n in expected]
        by_number = {n: row for n, row in by_number.items() if n in expected}
    elif expected:
        limit = max(expected)
        expected.update(range(1, limit+1))
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    folder = ROOT / digest
    folder.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(path) as doc:
        candidates = defaultdict(list)
        bounds = []
        headings = []
        choice_rows = set()
        for i, page in enumerate(doc):
            words = page.get_text("words", sort=True)
            # 投影與截圖採用同樣解析度，避免把字型外框當成實際筆畫。
            ink_rows = ()
            if not page.rotation:
                pix = page.get_pixmap(matrix=pymupdf.Matrix(2,2), colorspace=pymupdf.csGRAY, alpha=False)
                gray = Image.frombytes("L", (pix.width, pix.height), pix.samples)
                ink_rows = gray.point(lambda v: 255 if v < 245 else 0).getprojection()[1]
            bounds.append(body_bounds(words, page.cropbox.height))
            for _, line, label in printed_lines(words):
                ordered = sorted(line, key=lambda w: w[0])
                first_word = ordered[0]
                if len(ordered) > 1 and FIRST_OPTION.match("".join(w[4] for w in ordered[1:])):
                    choice_rows.add((i, line_boundary(ink_rows, first_word[1]), first_word[0]))
                heading = PASSAGE.match(label)
                if heading:
                    y = line_boundary(ink_rows, min(w[1] for w in line))
                    headings.append((int(heading[1]), int(heading[2]), (i, y)))
            for x, y, right, bottom, word, *_ in words:
                match = re.fullmatch(r"(\d{1,3})(?:[.、．]|(?=[一-鿿「]).*)?", word)
                number = int(match[1]) if match else printed_number(word[0])
                if number in expected and x < page.cropbox.width * 0.2:
                    candidates[number].append((i, line_boundary(ink_rows, y), x))
        # 由多個不同題號共同決定題號欄，避免表格數字與頁首代碼干擾。
        support = Counter()
        for locations in candidates.values():
            support.update({round(x/4) for _, _, x in locations})
        if not support:
            return rows
        column = max(support, key=lambda k: (support[k]+support[k-1]+support[k+1], support[k], -k))*4
        anchors = {}
        for n, locations in candidates.items():
            near = [loc for loc in locations if abs(loc[2]-column) <= 10]
            if len(near) > 1:
                choices = [loc for loc in near if loc in choice_rows]
                if len(choices) == 1:
                    near = choices
            if len(near) == 1:
                anchors[n] = near[0]
        def crop(begin, finish):
            first, top = begin
            last, stop = finish
            strips = []
            for i in range(first, last+1):
                page = doc[i]
                height = page.cropbox.height
                start = top if i == first else 0
                end = stop if i == last else height
                if i != first:
                    start = bounds[i][0]
                end = min(end, bounds[i][1])
                if end <= start:
                    continue
                rect = pymupdf.Rect(0,max(0,start),page.cropbox.width,end)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(2,2),clip=rect*page.rotation_matrix,alpha=False)
                img = Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
                ink = ImageChops.invert(img.convert("L")).point(lambda v: 255 if v>40 else 0).getbbox()
                if ink:
                    strips.append(img.crop((0,max(0,ink[1]-3),img.width,min(img.height,ink[3]+3))))
            return strips

        starts, shared = {}, {}
        for a, b, heading in headings:
            if not (a in anchors and a <= b <= max(expected) and heading < anchors[a][:2]):
                continue
            if a - 1 in anchors and heading <= anchors[a - 1][:2]:
                continue
            passage = crop(heading, anchors[a][:2])
            if passage:
                starts[a] = heading
                for member in range(a, b + 1):
                    shared[member] = passage
        for n, (first, top, _) in sorted(anchors.items()):
            if n+1 in anchors:
                last, stop, _ = anchors[n+1]
            elif n == max(expected):
                last, stop = len(doc)-1, doc[-1].cropbox.height
            else:
                continue
            if (last, stop) <= (first, top):
                continue
            if n + 1 in starts:
                last, stop = starts[n + 1]
            strips = crop((first, top), (last, stop))
            if strips and n in shared:
                strips = shared[n] + strips
            if not strips:
                continue
            picture = Image.new("RGB",(max(im.width for im in strips),sum(im.height for im in strips)), "white")
            offset = 0
            for im in strips:
                picture.paste(im,(0,offset))
                offset += im.height
            with NamedTemporaryFile(dir=folder,delete=False,suffix=".png") as handle:
                picture.save(handle,format="PNG")
            Path(handle.name).replace(folder / f"{n}.png")
            by_number[n] = [n,f"【原卷圖 {digest}/{n}】",*(["見原卷圖"]*4),""]
            skipped[:] = [k for k in skipped if k != n]
    skipped.extend(sorted(expected - by_number.keys() - set(skipped)))
    return [by_number[n] for n in sorted(by_number)]
