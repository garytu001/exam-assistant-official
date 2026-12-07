import sqlite3
import json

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
        """)

    def papers(self):
        return [r[0] for r in self.db.execute("SELECT DISTINCT paper FROM questions ORDER BY paper")]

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
        return list(self.db.execute("""SELECT q.id,num,stem,opts,q.key,
            COUNT(CASE WHEN a.key<>'' AND a.choice<>a.key THEN 1 END) AS errors
            FROM questions q LEFT JOIN attempts a ON a.qid=q.id WHERE paper=? GROUP BY q.id""",(paper,)))

    def record(self,sheet,choices):
        with self.db:
            self.db.executemany("INSERT INTO attempts(qid,choice,key) VALUES(?,?,?)",
                                [(r[0],c,r[4]) for r,c in zip(sheet,choices)])
