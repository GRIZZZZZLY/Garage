"""Настоящие действия в окне. Считаем вызовы до выхода из Garage."""

import tempfile
import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch

from garage.elm import ElmClient
from garage.library import Library, ROOT
from garage.virtual_elm import VirtualELM327

try:
    import tkinter as tk
    from tkinter import ttk
    from garage.app import GarageApp, PAGES
except ImportError:
    tk = None


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


@unittest.skipIf(tk is None, "Нет Tkinter")
class IdleDesktopTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=ROOT))
        self.path = Path(folder) / "garage.sqlite3"
        self.errors = []

    def window(self):
        self.session = self.enterContext(ExitStack())
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Нет графического сеанса Tk — {exc}")
        root.withdraw()
        root.report_callback_exception = lambda t, e, tb: self.errors.append(e)
        db = self.session.enter_context(closing(Library(self.path)))
        app = GarageApp(root, db)
        root.update()
        self.session.callback(app.close)
        return app

    def click(self, app, name):
        button = next(
            b
            for b in descendants(app.body)
            if isinstance(b, tk.Button) and b["text"] == name
        )
        button.invoke()
        app.root.update()
        self.assertEqual(self.errors, [])

    def test_start_navigation_import_check_and_restart_are_idle(self):
        with (
            patch.object(ElmClient, "initialize") as initialize,
            patch.object(VirtualELM327, "exchange") as send,
            patch("garage.drive.text_window") as dialog,
        ):
            app = self.window()
            self.click(app, "Проверка ПК")
            self.assertIn("USB ELM327 отключён", dialog.call_args.args[-1])
            self.assertIn("Можно запускать", dialog.call_args.args[-1])
            app.switch("kalina")
            with patch(
                "garage.app.filedialog.askopenfilename",
                return_value=str(ROOT / "examples/kalina-ok.json"),
            ):
                app.import_file()
            app.drive.go(290)
            self.click(app, "Сохранить снимок")
            for page in range(len(PAGES)):
                app.navigate(page)
                app.root.update()
            app.navigate(0)
            app.drive.tick()
            self.session.close()
            app = self.window()
            self.assertEqual((app.car.profile, app.seconds), ("kalina", 300))
            self.session.close()
            self.assertEqual(self.errors, [])
            initialize.assert_not_called()
            send.assert_not_called()

    def test_all_settings_in_both_profiles_are_local(self):
        with (
            patch.object(ElmClient, "initialize") as initialize,
            patch.object(VirtualELM327, "exchange") as send,
            patch("garage.sections.messagebox.askyesno", return_value=True),
        ):
            app = self.window()
            app.navigate(3)
            for profile in ("logan", "kalina"):
                app.switch(profile)
                before = app.car.config()
                self.click(app, "Сохранить копию")
                fields = [
                    w for w in descendants(app.body) if isinstance(w, ttk.Combobox)
                ]
                self.assertEqual(len(fields), 6)  # Пять настроек и выбор копии.
                for field in fields[:5]:
                    field.current(len(field["values"]) - 1)
                    field.event_generate("<<ComboboxSelected>>")
                    app.root.update()
                self.click(app, "Применить")
                self.assertEqual(len(app.car.events()[0][2].changes), 5)
                self.click(app, "Вернуть предыдущую")
                self.assertEqual(app.car.config(), before)
                with patch(
                    "garage.sections.filedialog.askopenfilename",
                    return_value=str(
                        ROOT / "config-examples" / f"{profile}-enabled.json"
                    ),
                ):
                    self.click(app, "Загрузить JSON")
                self.click(app, "Восстановить")
                self.assertEqual(app.car.config(), before)
            initialize.assert_not_called()
            send.assert_not_called()

    def test_only_explicit_simulation_runs_one_cycle(self):
        seen = []
        exchange = VirtualELM327.exchange

        def monitor(adapter, request):
            seen.append(request)
            return exchange(adapter, request)

        with (
            patch.object(VirtualELM327, "exchange", monitor),
            patch("garage.drive.text_window"),
        ):
            app = self.window()
            self.assertFalse(seen)
            self.click(app, "Виртуальный ELM327")
            expected = [
                s.encode() + b"\r"
                for s in (
                    "ATZ",
                    "ATE0",
                    "ATL0",
                    "ATS1",
                    "ATH0",
                    "ATSP0",
                    "010C",
                    "0105",
                    "010D",
                    "03",
                    "07",
                    "0A",
                )
            ]
            self.assertEqual(seen, expected)
            app.switch("kalina")
            app.root.update()
            self.assertEqual(seen, expected)
