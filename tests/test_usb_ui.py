"""Выбор USB в окне Tk. Все запросы к драйверу перехватываются до запуска окна."""

import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from garage.library import Library, ROOT

try:
    import tkinter as tk
    from garage.app import GarageApp, PAGES
except ImportError:
    tk = None


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


@unittest.skipIf(tk is None, "Нет Tkinter")
class UsbWindowTest(unittest.TestCase):
    def setUp(self):
        self.driver = Mock()
        self.load = self.enterContext(
            patch("garage.usb.import_module", return_value=self.driver)
        )
        self.driver.ports.return_value = [
            SimpleNamespace(device="COM12", vid=10, pid=11)
        ]
        self.confirm = self.enterContext(
            patch("garage.usb_ui.messagebox.askyesno", return_value=False)
        )
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda t, e, tb: self.errors.append(e)
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=ROOT))
        self.lib = self.enterContext(closing(Library(Path(folder) / "test.sqlite3")))
        self.app = GarageApp(self.root, self.lib)
        self.addCleanup(self.shutdown)
        self.root.update()

    def shutdown(self):
        if self.root is not None:
            self.app.close()
            if self.app.usb_dialog is not None:
                self.pump(lambda: self.app.usb_dialog is None)
        self.assertEqual(self.errors, [])

    def pump(self, done):
        deadline = time.monotonic() + 3
        while not done():
            self.assertLess(
                time.monotonic(), deadline, "Окно не дождалось окончания проверки"
            )
            self.root.update()
            self.assertEqual(self.errors, [])
            time.sleep(0.005)

    def dialog(self):
        next(
            b
            for b in descendants(self.app.body)
            if isinstance(b, tk.Button) and b["text"] == "USB ELM327"
        ).invoke()
        self.root.update()
        self.assertEqual(self.errors, [])
        return self.app.usb_dialog

    def choose(self):
        ui = self.dialog()
        self.load.assert_not_called()
        ui.refresh.invoke()
        self.pump(lambda: not ui.busy)
        self.assertEqual((ui.port.current(), ui.baud.current()), (-1, -1))
        self.assertEqual(ui.start["state"], "disabled")
        ui.port.current(0)
        ui.changed()
        self.assertEqual(ui.start["state"], "disabled")
        ui.baud.set("38400")
        ui.changed()
        self.assertEqual(ui.start["state"], "normal")
        return ui

    def test_idle_actions_never_load_usb(self):
        for page in range(len(PAGES)):
            self.app.navigate(page)
            self.root.update()
        self.app.navigate(0)
        with patch("garage.drive.text_window"):
            self.app.drive.check_pc()
            self.app.drive.elm()
        self.app.switch("kalina")
        ui = self.dialog()
        ui.close()
        self.load.assert_not_called()

    def test_list_does_not_select_refresh_clears_and_no_means_no(self):
        ui = self.choose()
        ui.start.invoke()
        self.confirm.assert_called_once()
        self.assertEqual(self.confirm.call_args.kwargs["default"], "no")
        self.assertIn("COM12", self.confirm.call_args.args[1])
        self.assertIn("38400", self.confirm.call_args.args[1])
        self.driver.device.assert_not_called()
        self.driver.ports.return_value = []
        ui.refresh.invoke()
        self.pump(lambda: not ui.busy)
        self.assertEqual(ui.port.current(), -1)
        self.assertEqual(ui.start["state"], "disabled")
        self.assertIn("не найдены", ui.note["text"])
        self.driver.device.assert_not_called()

    def test_virtual_settings_do_not_touch_usb(self):
        self.app.navigate(3)
        for profile in ("logan", "kalina"):
            self.app.switch(profile)
            path = ROOT / "config-examples" / f"{profile}-enabled.json"
            self.confirm.return_value = True
            with patch(
                "garage.sections.filedialog.askopenfilename", return_value=str(path)
            ):
                for name in ("Загрузить JSON", "Вернуть предыдущую"):
                    next(
                        b
                        for b in descendants(self.app.body)
                        if isinstance(b, tk.Button) and b["text"] == name
                    ).invoke()
                    self.root.update()
            self.assertEqual(len(self.app.car.events()), 2)
        self.load.assert_not_called()

    def test_shutdown_during_recheck_cancels_before_open(self):
        ui = self.choose()
        self.confirm.return_value = True
        started, release = Event(), Event()

        def delayed():
            started.set()
            release.wait(2)
            return self.driver.ports.return_value

        self.driver.ports.side_effect = delayed
        ui.start.invoke()
        try:
            self.pump(started.is_set)
            self.app.close()
            self.assertTrue(ui.cancel.is_set())
        finally:
            release.set()
        self.pump(lambda: self.app.usb_dialog is None)
        self.root = None
        self.driver.device.assert_not_called()

    def test_close_failure_shown_instead_of_success(self):
        ui = self.choose()
        self.confirm.return_value = True
        device = self.driver.device.return_value
        device.is_open = True
        device.write.return_value = 4
        device.read.return_value = b"ELM327 v1.5\r>"
        device.close.side_effect = OSError("PRIVATE-ID")
        with patch("garage.usb_ui.messagebox.showerror") as warning:
            ui.start.invoke()
            self.pump(lambda: self.app.usb_dialog is None)
            warning.assert_called_once()
            self.assertIn("закрыть порт", warning.call_args.args[1])
            self.assertNotIn("PRIVATE-ID", warning.call_args.args[1])

    def test_success_only_after_confirmation_and_not_saved(self):
        before = self.lib.db.total_changes
        ui = self.choose()
        self.confirm.return_value = True
        device = self.driver.device.return_value
        device.is_open = True
        device.close.side_effect = lambda: setattr(device, "is_open", False)
        device.write.return_value = 4
        device.read.return_value = b"ELM327 v2.1\r>"
        ui.start.invoke()
        self.assertTrue(ui.busy)
        ui.start.invoke()
        self.pump(lambda: not ui.busy)
        self.driver.device.assert_called_once_with(38400)
        self.assertEqual(device.port, "COM12")
        device.open.assert_called_once()
        device.write.assert_called_once_with(b"ATI\r")
        device.close.assert_called_once()
        self.assertIn("ELM327 v2.1", ui.note["text"])
        self.assertEqual(self.lib.db.total_changes, before)
        ui.close()
        other = self.dialog()
        self.assertEqual((other.port.current(), other.baud.current()), (-1, -1))
        self.assertNotIn("ELM327 v2.1", other.note["text"])
        self.assertEqual(self.driver.ports.call_count, 2)

    def test_cancel_during_read_waits_for_close(self):
        ui = self.choose()
        self.confirm.return_value = True
        device = self.driver.device.return_value
        device.is_open = True
        device.write.return_value = 4
        device.close.side_effect = lambda: setattr(device, "is_open", False)
        reading, release = Event(), Event()

        def wait_for_cancel(size):
            reading.set()
            release.wait(2)
            return b""

        device.read.side_effect = wait_for_cancel
        ui.start.invoke()
        try:
            self.pump(reading.is_set)
            ui.dismiss.invoke()
            self.assertTrue(ui.cancel.is_set())
            self.assertIsNotNone(self.app.usb_dialog)
        finally:
            release.set()
        self.pump(lambda: self.app.usb_dialog is None)
        device.close.assert_called_once()
        device.write.assert_called_once_with(b"ATI\r")

    def test_missing_module_shows_local_instructions(self):
        ui = self.dialog()
        self.load.side_effect = ImportError
        ui.refresh.invoke()
        self.pump(lambda: not ui.busy)
        self.assertIn("pySerial 3.5", ui.note["text"])
        self.assertEqual(ui.start["state"], "disabled")
        self.driver.device.assert_not_called()
