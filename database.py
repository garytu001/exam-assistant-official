import sqlite3
import json
from practice import is_correct
from paper_catalog import infer_classification, normalize_subject

class QuestionBank:
    def __init__(self,path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS questions(
        id INTEGER PRIMARY KEY, paper TEXT, num INTEGER, stem TEXT, opts TEXT, key TEXT,
        UNIQUE(paper,num));
        CREATE TABLE IF NOT EXISTS attempts(
        id INTEGER PRIMARY KEY, qid INTEGER, choice TEXT, key TEXT, time TEXT DEFAULT
        (datetime('now','localtime')));
        CREATE TABLE IF NOT EXISTS practice_draft(
        slot INTEGER PRIMARY KEY CHECK(slot=1), payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS attempts_question ON attempts(qid,id);
        CREATE TABLE IF NOT EXISTS practice_results(
        id INTEGER PRIMARY KEY, paper TEXT NOT NULL, mode TEXT NOT NULL,
        total INTEGER NOT NULL, graded INTEGER NOT NULL, correct INTEGER NOT NULL,
        time TEXT NOT NULL DEFAULT (datetime('now','localtime')));
        CREATE TABLE IF NOT EXISTS paper_classification(
        paper TEXT PRIMARY KEY, subject TEXT NOT NULL, year INTEGER);
        """)

    def papers(self):
        return [r[0] for r in self.db.execute("SELECT DISTINCT paper FROM questions ORDER BY paper")]

    def catalog(self):
        overrides = {paper: (subject, year) for paper, subject, year in
                     self.db.execute("SELECT paper,subject,year FROM paper_classification")}
        return {paper: overrides.get(paper) or infer_classification(paper) for paper in self.papers()}

    def classify(self, paper, subject, year):
        subject = normalize_subject(subject)
        if not subject or paper not in self.papers():
            raise ValueError("請選擇已儲存的試卷並填寫科目。")
        with self.db:
            self.db.execute("""INSERT INTO paper_classification(paper,subject,year) VALUES(?,?,?)
                ON CONFLICT(paper) DO UPDATE SET subject=excluded.subject,year=excluded.year""",
                (paper, subject, year))

    def history(self):
        return self.db.execute("""SELECT time,paper,num,choice,a.key FROM attempts a
            JOIN questions q ON q.id=a.qid ORDER BY a.id DESC""")

    def save(self,paper,rows):
        with self.db:
            self.db.executemany("""INSERT INTO questions(paper,num,stem,opts,key) VALUES(?,?,?,?,?)
                ON CONFLICT(paper,num) DO UPDATE SET stem=excluded.stem,opts=excluded.opts,key=excluded.key""",
                [(paper,n,s,json.dumps(opts,ensure_ascii=False),k) for n,s,*opts,k in rows])

    def load(self,paper):
        data=self.db.execute("SELECT num,stem,opts,key FROM questions WHERE paper=? ORDER BY num",(paper,))
        return [[n,s,*json.loads(opts),k] for n,s,opts,k in data]


    def pool(self,paper):
        return self.pools([paper])[0]

    def pools(self, papers):
        if not papers:
            return [], {}
        placeholders = ",".join("?" for _ in papers)
        rows = self.db.execute(f"""SELECT q.id,num,stem,opts,q.key,
            COUNT(CASE WHEN a.key<>'' AND a.key<>'送分' AND (a.choice='' OR instr(a.key,a.choice)=0) THEN 1 END) AS errors
            ,q.paper FROM questions q LEFT JOIN attempts a ON a.qid=q.id
            WHERE q.paper IN ({placeholders}) GROUP BY q.id""", papers)
        pool, sources = [], {}
        for row in rows:
            pool.append(row[:6])
            sources[row[0]] = row[6]
        return pool, sources

    def record(self, sheet, choices, *, paper=None, mode=None):
        if len(sheet) != len(choices) or not sheet or len({r[0] for r in sheet}) != len(sheet):
            raise ValueError("題目與作答數量不一致。")
        if any(c not in ("", "A", "B", "C", "D") for c in choices):
            raise ValueError("作答只接受 A 至 D 或未答。")
        with self.db:
            self.db.executemany("INSERT INTO attempts(qid,choice,key) VALUES(?,?,?)",
                                [(r[0],c,r[4]) for r,c in zip(sheet,choices)])
            if paper is not None and mode is not None:
                results = [is_correct(choice, row[4]) for row, choice in zip(sheet, choices)]
                self.db.execute("""INSERT INTO practice_results(paper,mode,total,graded,correct)
                                   VALUES(?,?,?,?,?)""",
                                (paper, mode, len(results), sum(r is not None for r in results),
                                 sum(r is True for r in results)))
            self.db.execute("DELETE FROM practice_draft WHERE slot=1")

    def practice_results(self, paper=None, mode=None):
        return list(self.db.execute("""SELECT time,paper,mode,total,graded,correct
            FROM practice_results
            WHERE (paper=? OR ? IS NULL) AND (mode=? OR ? IS NULL)
            ORDER BY id""", (paper, paper, mode, mode)))

    def result_scopes(self):
        return [row[0] for row in self.db.execute("SELECT DISTINCT paper FROM practice_results ORDER BY paper")]

    def question(self, qid):
        return self.db.execute("SELECT paper,num,stem,opts,key FROM questions WHERE id=?", (qid,)).fetchone()

    def question_history(self, qid):
        return self.db.execute("SELECT time,choice,key FROM attempts WHERE qid=? ORDER BY id DESC", (qid,))

    def mistakes(self, paper=None):
        stats = self.stats(paper)
        rows = self.db.execute("""SELECT id,paper,num FROM questions
            WHERE paper=? OR ? IS NULL ORDER BY paper,num""", (paper, paper))
        mistakes = [(qid, name, num, stats[qid]) for qid, name, num in rows
                    if qid in stats and stats[qid]["errors"]]
        return sorted(mistakes, key=lambda row: row[3]["last_error_id"], reverse=True)

    def stats(self, paper):
        return self.stats_for_papers([paper] if paper is not None else None)

    def stats_for_papers(self, papers):
        if papers is not None and not papers:
            return {}
        where = "" if papers is None else "WHERE q.paper IN (" + ",".join("?" for _ in papers) + ")"
        rows = self.db.execute(f"""SELECT a.qid,a.choice,a.key,a.time,a.id FROM attempts a
            JOIN questions q ON q.id=a.qid {where} ORDER BY a.id""", papers or ())
        result = {}
        for qid, choice, key, stamp, aid in rows:
            data = result.setdefault(qid, {"attempts": 0, "graded": 0, "errors": 0, "last_wrong": False})
            data["attempts"] += 1
            correct = is_correct(choice, key)
            if correct is not None:
                data["graded"] += 1
                data["errors"] += not correct
                data["last_wrong"] = not correct
                if not correct:
                    data["last_error"] = stamp
                    data["last_error_id"] = aid
        return result

    def save_draft(self, payload):
        with self.db:
            self.db.execute("INSERT INTO practice_draft(slot,payload) VALUES(1,?) "
                            "ON CONFLICT(slot) DO UPDATE SET payload=excluded.payload",
                            (json.dumps(payload, ensure_ascii=False),))

    def load_draft(self):
        row = self.db.execute("SELECT payload FROM practice_draft WHERE slot=1").fetchone()
        if row:
            try:
                return json.loads(row[0])
            except (ValueError, TypeError) as exc:
                raise ValueError("儲存的練習進度無法讀取，請重新開始練習。") from exc
        return None
