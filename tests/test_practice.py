import copy
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database import QuestionBank
from practice import PracticeSession, is_correct, select_questions


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.db = QuestionBank(":memory:")
        self.db.save("卷一", [[n, f"題目 {n}", "甲", "乙", "丙", "丁", key]
                                for n, key in enumerate(("A", "B/D", "送分", "", "C"), 1)])
        self.pool = self.db.pool("卷一")

    def tearDown(self):
        self.db.db.close()

    def test_scoring_special_answers_and_unanswered(self):
        self.assertTrue(is_correct("D", "B/D"))
        self.assertFalse(is_correct("A", "B/D"))
        self.assertFalse(is_correct("", "B/D"))
        self.assertTrue(is_correct("", "送分"))
        self.assertIsNone(is_correct("C", ""))
        s = PracticeSession("卷一", "隨機出題", self.pool, ["A", "D", "", "B", ""])
        self.assertEqual(s.summary(), {"total": 5, "answered": 3, "correct": 3,
                                      "wrong": 1, "graded": 4, "pending": 1, "score": 75.0})
        s.finished = True
        self.assertEqual(s.indices("答錯"), [4])
        self.assertEqual(s.indices("待補答案"), [3])
        self.assertEqual(s.indices("未答"), [2, 4])
        self.assertEqual(PracticeSession("空答案", "隨機出題", [self.pool[3]]).summary()["score"], None)

    def test_sampling_does_not_mutate_and_caps_count(self):
        original = list(self.pool)
        rows = select_questions(self.pool, "隨機出題", 50)
        self.assertEqual(self.pool, original)
        self.assertEqual(len(rows), 5)
        self.assertEqual(len({r[0] for r in rows}), 5)
        self.assertEqual([r[1] for r in select_questions(self.pool[::-1], "依原卷順序", 2)], [1, 2])
        for count in (0, -1, 1.1, True):
            with self.assertRaises(ValueError):
                select_questions(self.pool, "隨機出題", count)
        with self.assertRaises(ValueError):
            select_questions([], "隨機出題", 1)

    def test_wrong_questions_clear_on_later_correct_answer(self):
        self.db.record(self.pool[:2], ["B", "A"])
        self.db.record(self.pool[:1], ["A"])
        stats = self.db.stats("卷一")
        wrong = select_questions(self.db.pool("卷一"), "只出錯題", 10, stats)
        self.assertEqual([r[1] for r in wrong], [2])
        targeted = select_questions(self.db.pool("卷一"), "針對性出題", 1, stats)
        self.assertEqual(targeted[0][1], 2)
        unseen = select_questions(self.db.pool("卷一"), "未練習題", 10, stats)
        self.assertEqual({r[1] for r in unseen}, {3, 4, 5})
        self.db.record([self.pool[1]], ["D"])
        with self.assertRaises(ValueError):
            select_questions(self.db.pool("卷一"), "只出錯題", 5, self.db.stats("卷一"))

    def test_pending_answer_does_not_clear_previous_mistake(self):
        row = self.pool[0]
        self.db.record([row], ["B"])
        pending = list(row)
        pending[4] = ""
        self.db.record([pending], ["A"])
        self.assertTrue(self.db.stats("卷一")[row[0]]["last_wrong"])
        self.assertEqual(self.db.pool("卷一")[0][-1], 1)

    def test_draft_round_trip_and_atomic_submission(self):
        s = PracticeSession("卷一", "隨機出題", self.pool, ["A", "D", "C", "", "B"], {0, 4}, 4, 93.5)
        self.db.save_draft(s.to_payload())
        restored = PracticeSession.from_payload(self.db.load_draft())
        self.assertEqual(restored.choices, s.choices)
        self.assertEqual(restored.marked, {0, 4})
        self.assertEqual(restored.index, 4)
        self.assertEqual(restored.elapsed, 93.5)
        self.assertFalse(restored.finished)
        # A database failure mid-submission must roll back attempts and retain the draft.
        self.db.db.execute("CREATE TRIGGER fail_attempt BEFORE INSERT ON attempts WHEN NEW.choice='D' BEGIN SELECT RAISE(ABORT, 'test'); END")
        with self.assertRaises(sqlite3.DatabaseError):
            self.db.record(s.sheet, s.choices)
        self.assertEqual(len(list(self.db.history())), 0)
        self.assertIsNotNone(self.db.load_draft())
        self.db.db.execute("DROP TRIGGER fail_attempt")
        self.db.record(s.sheet, s.choices)
        self.assertIsNone(self.db.load_draft())
        self.assertEqual(len(list(self.db.history())), 5)

    def test_invalid_drafts_fail_cleanly(self):
        payload = PracticeSession("卷一", "隨機出題", self.pool).to_payload()
        for field, value in (("index", -1), ("choices", ["A"]), ("marked", [99]),
                             ("elapsed", float("nan")), ("version", 99), ("sheet", [])):
            bad = copy.deepcopy(payload)
            bad[field] = value
            with self.assertRaises(ValueError):
                PracticeSession.from_payload(bad)
        for bad in (None, [], {}, "broken"):
            with self.assertRaises(ValueError):
                PracticeSession.from_payload(bad)

    def test_existing_database_upgrade_preserves_records(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.sqlite3"
            old = sqlite3.connect(path)
            old.executescript("""CREATE TABLE questions(id INTEGER PRIMARY KEY, paper TEXT,
                num INTEGER, stem TEXT, opts TEXT, key TEXT, UNIQUE(paper,num));
                CREATE TABLE attempts(id INTEGER PRIMARY KEY, qid INTEGER, choice TEXT,
                key TEXT, time TEXT); INSERT INTO questions VALUES(1,'old',1,'stem','[]','A');
                INSERT INTO attempts VALUES(1,1,'B','A','2026-01-01');""")
            old.close()
            upgraded = QuestionBank(path)
            self.assertEqual(upgraded.pool("old")[0][-1], 1)
            self.assertEqual(len(list(upgraded.history())), 1)
            self.assertEqual([item[0] for item in upgraded.mistakes()], [1])
            self.assertEqual(upgraded.practice_results(), [])
            self.assertIsNone(upgraded.load_draft())
            upgraded.db.close()


class PanelTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from tkinter import ttk
        from practice_ui import PracticePanel
        self.root = tk.Tk()
        self.root.withdraw()
        self.db = QuestionBank(":memory:")
        self.db.save("測試卷", [[n, f"試題 {n}", "甲", "乙", "丙", "丁", key]
                                for n, key in enumerate(("A", "B/D", "送分", ""), 1)])
        self.recorded = 0

        def render(widget, text, **kwargs):
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.insert("1.0", text)
            widget.configure(state="disabled")

        def on_record():
            self.recorded += 1

        self.panel = PracticePanel(ttk.Frame(self.root), self.db, render, on_record)

    def tearDown(self):
        self.panel.close()
        self.db.db.close()
        self.root.destroy()

    def test_answer_pause_filter_and_submit_once(self):
        p = self.panel
        p.mode.set("依原卷順序")
        p.start()
        p.answer("C")
        p.mark()
        p.move(1)
        p.answer("D")
        p.toggle_pause()
        p.answer("A")
        self.assertEqual(p.session.choices[1], "D")
        p._clock -= 100
        p._sync_time()
        self.assertLess(p.session.elapsed, 10)
        p.toggle_pause()
        with patch("practice_ui.messagebox.askyesno", return_value=False):
            p.submit()
        self.assertFalse(p.session.finished)
        self.assertEqual(p.view.get(), "未答")
        self.assertEqual(p.session.index, 2)
        with patch("practice_ui.messagebox.askyesno", return_value=True):
            p.submit()
        self.assertTrue(p.session.finished)
        self.assertIsNone(self.db.load_draft())
        p.submit()
        self.assertEqual(self.recorded, 1)
        self.assertEqual(len(list(self.db.history())), 4)
        self.assertEqual(
            [row[1:] for row in self.db.practice_results("測試卷｜全部年份", "依原卷順序")],
            [("測試卷｜全部年份", "依原卷順序", 4, 3, 2)])
        p.view.set("答錯")
        p.change_filter()
        self.assertEqual(p.session.index, 0)
        self.assertEqual(p.nav.get_children(), ("0",))
        p.retry()
        self.assertEqual(len(p.session.sheet), 1)
        self.assertEqual(p.session.choices, [""])
        self.assertFalse(p.session.finished)

    def test_resume_paused_and_count_validation(self):
        p = self.panel
        p.count.set("abc")
        with self.assertRaisesRegex(ValueError, "正整數"):
            p.start()
        p.count.set("2")
        p.start()
        p.answer("B")
        p.mark()
        p.move(1)
        p.persist()
        p.session = None
        p._restore()
        self.assertTrue(p.paused)
        self.assertEqual(p.session.choices, ["B", ""])
        self.assertEqual(p.session.marked, {0})
        self.assertEqual(p.session.index, 1)

    def test_shortcuts_respect_input_fields_and_pause(self):
        p = self.panel
        p.start()
        with patch.object(p, "winfo_viewable", return_value=True):
            p._key(SimpleNamespace(widget=p.display, keysym="F2", state=0))
            self.assertEqual(p.session.choices[0], "B")
            p._key(SimpleNamespace(widget=p.display, keysym="F6", state=0))
            self.assertEqual(p.session.marked, {0})
            p._key(SimpleNamespace(widget=p.selector, keysym="F3", state=0))
            self.assertEqual(p.session.choices[0], "B")
            p.toggle_pause()
            p._key(SimpleNamespace(widget=p.display, keysym="F3", state=0))
            self.assertEqual(p.session.choices[0], "B")


    def test_subject_year_scope_keeps_original_questions_and_resumes(self):
        from paper_catalog import ALL_YEARS, year_label
        p = self.panel
        older = "111年普通考試 財稅行政 民法"
        newer = "2026年高考三級 財稅行政 民法"
        unknown = "補充題"
        other = "115年高考三級 財稅行政 稅務法規"
        for paper in (older, newer, unknown, other):
            self.db.save(paper, [[1, paper, "甲", "乙", "丙", "丁", "A"]])
        self.db.classify(unknown, "民 法", None)
        p.refresh_papers(newer)
        self.assertEqual(p.subject.get(), "民法")
        self.assertEqual(p.year.get(), ALL_YEARS)
        self.assertEqual(tuple(p.year_selector["values"]), (ALL_YEARS, year_label(115), year_label(111), year_label(None)))
        p.mode.set("依原卷順序")
        p.start()
        self.assertEqual([p.session.sources[row[0]] for row in p.session.sheet], [newer, older, unknown])
        self.assertEqual([row[1] for row in p.session.sheet], [1, 1, 1])
        p.answer("B")
        p.jump(1)
        p.answer("A")
        p.session = None
        p._restore()
        self.assertTrue(p.paused)
        self.assertEqual(p.session.choices, ["B", "A", ""])
        self.assertEqual(p.session.sources[p.session.sheet[1][0]], older)
        p.toggle_pause()
        p.jump(2)
        p.answer("A")
        p.submit()
        self.assertEqual(self.db.practice_results("民法｜全部年份")[0][3:], (3, 3, 2))
        self.assertEqual([row[1] for row in self.db.mistakes()], [newer])
        p.year.set(year_label(111))
        p.start()
        self.assertEqual(list(p.session.sources.values()), [older])
        self.assertEqual(p.session.paper, "民法｜民國 111 年")
        p.subject.set("稅務法規")
        p._subject_changed()
        self.assertEqual(p.year.get(), ALL_YEARS)
        self.assertEqual(p._selected_papers(), [other])


class AppSmokeTests(unittest.TestCase):
    def test_mistakes_and_trend_tabs_filter_real_records(self):
        import tkinter as tk
        from tkinter import ttk
        from history_ui import HistoryPanel
        from ui import App

        root = tk.Tk()
        root.withdraw()
        db = QuestionBank(":memory:")
        try:
            for name in ("甲卷", "乙卷"):
                db.save(name, [[1, "有答案", "A", "B", "C", "D", "A"],
                               [2, "待補題", "A", "B", "C", "D", ""]])
            first, second = db.pool("甲卷"), db.pool("乙卷")
            db.record(first, ["B", "A"])  # 舊版逐題紀錄
            db.record(first, ["B", ""], paper="甲卷", mode="隨機出題")
            db.record(second, ["B", ""], paper="乙卷", mode="依原卷順序")
            db.record(first, ["A", ""], paper="甲卷", mode="隨機出題")
            db.record(first[1:], ["C"], paper="甲卷", mode="隨機出題")
            panel = HistoryPanel(ttk.Frame(root), db, lambda w, t: App.replace(None, w, t))
            panel.tabs.select(panel.wrong_tab)
            panel.refresh()
            self.assertEqual(len(panel.wrong_table.get_children()), 1)
            panel.wrong_filter.current(2)
            panel._show_mistakes()
            self.assertEqual(panel.wrong_table.get_children(), (str(first[0][0]),))
            panel.wrong_table.selection_set(str(first[0][0]))
            panel._show_question()
            self.assertIn("當時答案 A", panel.detail.get("1.0", "end"))
            self.assertIn("有答案", panel.detail.get("1.0", "end"))

            panel.tabs.select(panel.trend_tab)
            panel.refresh()
            self.assertIn("選擇同一練習範圍", panel.trend_change.cget("text"))
            panel.trend_paper.current(db.papers().index("甲卷") + 1)
            panel.trend_mode.current(1)
            panel._show_trend()
            self.assertEqual(len(panel.trend_table.get_children()), 3)
            self.assertEqual(len(panel.points), 2)
            self.assertIn("50.0%", panel.trend_total.cget("text"))
            self.assertIn("上升 100.0 個百分點", panel.trend_change.cget("text"))
            panel.trend_paper.current(0)
            panel.trend_mode.current(5)
            panel._show_trend()
            self.assertEqual(len(panel.trend_table.get_children()), 1)
            self.assertEqual(len(panel.points), 1)
        finally:
            root.destroy()
            db.db.close()

    def test_bundled_papers_images_and_small_window(self):
        import importlib.util
        if importlib.util.find_spec("PIL") is None:
            self.skipTest("圖片整合測試需要 Pillow；其餘練習測試只需標準函式庫。")
        import shutil
        import tkinter as tk
        import ui
        source = Path(ui.__file__).parent
        if not (source / "題庫.sqlite3").exists():
            self.skipTest("此測試需要交付版內附的題庫。")
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy2(source / "題庫.sqlite3", Path(folder) / "題庫.sqlite3")
            root = tk.Tk()
            root.withdraw()
            with patch.object(ui, "ROOT", Path(folder)):
                app = ui.App(root)
            try:
                app.quiz.master.select(app.quiz)
                root.geometry("760x580")
                root.deiconify()
                root.update()
                p = app.practice
                for paper in app.db.papers():
                    rows = select_questions(app.db.pool(paper), "依原卷順序", 2)
                    p._begin(rows, paper, "依原卷順序")
                    root.update()
                    self.assertGreater(p.display.winfo_height(), 40)
                    self.assertTrue(p.submit_button.winfo_ismapped())
                    self.assertLessEqual(p.submit_button.winfo_x() + p.submit_button.winfo_width(),
                                         p.submit_button.master.winfo_width())
                    if ui.MARKER.search(rows[0][2]):
                        self.assertEqual(len(p.display.original_photos), 1)
                        original_width = p.display.original_photos[0].width()
                        p.zoom(1)
                        self.assertGreater(p.display.original_photos[0].width(), original_width)
                    p.answer("A")
                    p.jump(1)
                    root.update()
                    self.assertEqual(p.session.choices, ["A", ""])
                p.persist()
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
