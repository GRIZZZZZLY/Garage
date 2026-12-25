"""Проверки настоящих элементов Tk с временной SQLite и без окон выбора файла."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from garage.library import Library, ROOT
from garage.__main__ import main
from garage.source import load_recording

try:
    import tkinter as tk
    from tkinter import ttk
    from garage.app import GarageApp
except ImportError:
    tk = None


def children(parent):
    for w in parent.winfo_children():
        yield w
        yield from children(w)


@unittest.skipIf(tk is None, "Нет Tkinter")
class DesktopTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(folder.cleanup)
        self.db_path = Path(folder.name) / "test.sqlite3"
        self.errors = []
        self.open_app()
        self.addCleanup(self.close_app)

    def open_app(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Нет графического сеанса Tk — {exc}")
        self.root.withdraw()
        self.root.report_callback_exception = lambda t, e, tb: self.errors.append(e)
        self.lib = Library(self.db_path)
        self.app = GarageApp(self.root, self.lib)
        self.root.update()

    def close_app(self):
        self.app.close()
        self.lib.close()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def click(self, name):
        btn = next(
            b
            for b in children(self.app.body)
            if isinstance(b, tk.Button) and b["text"] == name
        )
        btn.invoke()
        self.root.update()

    def labels(self):
        return "\n".join(
            str(w["text"]) for w in children(self.app.body) if isinstance(w, tk.Label)
        )

    def test_sections_and_restart(self):
        self.assertIn("1 500 об/мин", self.labels())
        self.app.navigate(1)
        self.app.drive.metric(2)
        self.app.drive.go(80)
        self.click("Сохранить снимок")
        self.app.navigate(2)
        _, km, interval = [w for w in children(self.app.body) if type(w) is ttk.Entry]
        km.insert(0, "90000")
        interval.insert(0, "7500")
        self.click("Добавить")
        self.assertIn("97 500 км", self.labels())
        self.app.navigate(3)
        self.click("Сохранить копию")
        self.app.navigate(4)
        self.assertIn("SIM-LG-IPC", self.labels())
        self.app.switch("kalina")
        self.assertIn("SIM-KL-IPC", self.labels())
        self.assertEqual(self.app.car.works(), [])
        self.assertEqual(self.app.car.backups(), [])
        self.close_app()
        self.open_app()
        self.assertEqual(self.app.car.profile, "kalina")
        self.assertEqual(len(self.app.drive.snapshots), 0)
        self.app.switch("logan")
        self.assertEqual((self.app.seconds, self.app.metric), (80, 2))
        self.assertEqual(len(self.app.drive.snapshots), 1)
        self.assertEqual(len(self.app.car.backups()), 1)
        self.assertEqual(list(self.app.car.reminders().values()), [97500])
        self.app.drive.go(300)
        self.app.drive.menu.invoke(0)
        self.assertEqual(self.app.seconds, 80)

    def test_drafts_do_not_cross_profiles(self):
        self.app.navigate(3)
        first = next(w for w in children(self.app.body) if isinstance(w, ttk.Combobox))
        first.current(3)
        first.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertIn("80 %  →  100 %", self.labels())
        self.app.switch("kalina")
        self.assertNotIn("100 %", self.labels())
        self.app.switch("logan")
        self.assertIn("80 %  →  100 %", self.labels())
        self.app.navigate(4)
        self.assertIn("80 %", self.labels())
        self.assertNotIn("100 %", self.labels())

    def test_import_wrong_car_and_export_selected_time(self):
        self.app.drive.go(250)
        original = self.app.trip.id
        with patch(
            "garage.app.filedialog.askopenfilename",
            return_value=str(ROOT / "examples/kalina-ok.json"),
        ):
            with self.assertRaises(ValueError):
                self.app.import_file()
        self.assertEqual(self.app.trip.id, original)
        target = self.db_path.with_name("export.json")
        with patch(
            "garage.drive.filedialog.asksaveasfilename", return_value=str(target)
        ):
            self.click("JSON")
        exported = load_recording(target)
        self.assertEqual((exported.profile, exported.selected_s), ("logan", 250))
        self.assertEqual(exported.frames, self.app.trip.record.frames)

    def test_app_command_with_separate_database(self):
        path = self.db_path.with_name("separate.sqlite3")
        loop = tk.Tk.mainloop

        def finish_after_start(root):
            root.withdraw()

            def finish():
                root.quit()
                root.tk.call(root.protocol("WM_DELETE_WINDOW"))

            root.after(10, finish)
            loop(root)

        with patch.object(tk.Tk, "mainloop", finish_after_start):
            self.assertEqual(main(["app", "--db", str(path)]), 0)
        db = Library(path)
        self.addCleanup(db.close)
        self.assertEqual(
            db.db.execute("SELECT COUNT(*) FROM positions").fetchone()[0], 1
        )

    def test_preview_cancel_confirm_undo_and_restore(self):
        self.app.navigate(3)
        fields = [w for w in children(self.app.body) if isinstance(w, ttk.Combobox)]
        fields[3].current(1)
        fields[3].event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertIn("Выкл  →  Вкл", self.labels())
        self.assertIn("76 °C", self.labels())
        with patch("garage.sections.messagebox.askyesno", return_value=False):
            self.click("Применить")
        self.assertFalse(self.app.car.config().settings.temp)
        self.click("Отменить")
        self.assertFalse(self.app.drafts)
        self.click("Сохранить копию")
        config = ROOT / "config-examples/logan-enabled.json"
        with patch("garage.sections.messagebox.askyesno", return_value=True):
            with patch(
                "garage.sections.filedialog.askopenfilename", return_value=str(config)
            ):
                self.click("Загрузить JSON")
            self.app.navigate(1)
            self.assertIn("76 °C", self.labels())
            self.app.navigate(4)
            self.assertIn("45 с", self.labels())
            self.assertIn("100 %", self.labels())
            self.app.navigate(3)
            self.click("Исходные настройки")
            self.assertFalse(self.app.car.config().settings.temp)
            self.click("Вернуть предыдущую")
            self.assertTrue(self.app.car.config().settings.temp)
            self.click("Восстановить")
            self.assertFalse(self.app.car.config().settings.temp)
        self.assertEqual(len(self.app.car.events()), 4)

    def test_import_seek_snapshot_and_elm(self):
        with patch(
            "garage.app.filedialog.askopenfilename",
            return_value=str(ROOT / "examples/logan-timeout.json"),
        ):
            self.app.import_file()
        self.assertIn("Связь потеряна", self.labels())
        with patch("garage.drive.text_window") as dialog:
            self.click("Виртуальный ELM327")
            self.assertIn("Опрос остановлен", dialog.call_args.args[-1])
        self.app.drive.go(290)
        self.assertIn("1 578 об/мин", self.labels())
        self.app.drive.go(300)
        self.assertNotIn("1 578 об/мин", self.labels())
        self.app.navigate(1)
        self.assertIn("30 из 61", self.labels())
        self.app.drive.toggle()
        self.app.switch("kalina")
        self.assertIsNone(self.app.drive.timer)
        self.assertIn("61 из 61", self.labels())
