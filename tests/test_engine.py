"""Первое соединение 0.8. Порты и время эмулируются, журнал всегда временный."""

import io
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from itertools import count
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from garage.__main__ import main
from garage.engine import Session, _ask, read_supported
from garage.engine_log import last_session
from garage.library import Library, ROOT
from garage.usb import CloseError, UsbError, check_adapter

try:
    import tkinter as tk
    from garage.app import GarageApp
except ImportError:
    tk = None

SETUP = ["ATI", "ATD", "ATM0", "ATS1", "ATH1", "ATCAF1", "ATSP0"]
SINGLE = [*SETUP, "0100", "ATDPN", "ATPC"]
FLAGS = [
    "--profile",
    "logan",
    "--port",
    "COM12",
    "--baud",
    "38400",
    "--confirm",
    "--confirm-vehicle",
]


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = main(["usb", *args])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class Model:
    def __init__(self):
        self.opened = []
        self.closed = 0
        self.is_open = False
        self.sent = []
        self.buffer = b""
        self.responses = {
            "ATI": b"ELM327 v1.5",
            "0100": b"SEARCHING...\r7E8 06 41 00 08 18 00 00",
            "ATDPN": b"A6",
        }
        self.on_read = None

    def open(self):
        self.is_open = True
        self.opened.append(self.port)

    def close(self):
        self.is_open = False
        self.closed += 1

    def reset_input_buffer(self):
        self.buffer = b""

    def write(self, data):
        if (
            not self.is_open
            or self.buffer
            or data.count(b"\r") != 1
            or not data.endswith(b"\r")
        ):
            raise AssertionError("Неожиданная отправка")
        key = data[:-1].decode("ascii")
        self.sent.append(key)
        answer = self.responses.get(key, b"OK")
        if isinstance(answer, BaseException):
            raise answer
        self.buffer = b"" if answer is None else data + answer + b"\r\n>"
        return len(data)

    def read(self, size):
        if self.on_read:
            self.on_read()
        part, self.buffer = self.buffer[:4], self.buffer[4:]
        return part


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT)))
        self.log = self.dir / "engine.sqlite3"
        self.enterContext(patch("garage.engine_log.DATABASE", self.log))
        self.dev = Model()
        self.driver = Mock()
        self.driver.device.return_value = self.dev
        self.driver.ports.return_value = [
            SimpleNamespace(device="COM12", vid=14, pid=25, serial_number="SECRET-ID")
        ]
        self.load = self.enterContext(
            patch("garage.usb.import_module", return_value=self.driver)
        )
        self.enterContext(patch("garage.usb.monotonic", side_effect=count(0, 0.01)))

    def sessions(self):
        with closing(sqlite3.connect(self.log)) as db:
            db.row_factory = sqlite3.Row
            return db.execute("SELECT * FROM sessions ORDER BY id").fetchall()

    def run_scan(self, profile="logan", **kwargs):
        return read_supported(
            "COM12", 38400, profile, confirmed=True, vehicle_confirmed=True, **kwargs
        )


class EngineTest(Base):
    def test_wire_guard_rejects_unscheduled_read_or_arbitrary_command(self):
        state = Session("logan")
        state.start("ATI")
        state.accept(reply="ELM327 v1.5")
        for invalid in (
            "0100",
            "0140",
            "ATPC",
            "010C",
            "04",
            "ATZ",
            "03",
            "ATD\r04",
            b"ATD",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(UsbError):
                _ask(self.dev, state, invalid, None)
        self.assertEqual(self.dev.sent, [])

    def test_adapter_permission_is_not_vehicle_permission(self):
        for first, second in ((True, False), (False, True), (True, 1), ("true", True)):
            with self.assertRaises(UsbError):
                read_supported(
                    "COM12", 38400, "logan", confirmed=first, vehicle_confirmed=second
                )
        self.load.assert_not_called()
        check_adapter("COM12", 38400, confirmed=True)
        self.assertEqual(self.dev.sent, ["ATI"])
        self.assertFalse(self.log.exists())

    def test_cli_mandatory_arguments_and_rejections(self):
        for flags in (
            FLAGS[:-1],
            FLAGS[:-2] + FLAGS[-1:],
            FLAGS[2:],
            FLAGS + ["--profile", "kalina"],
            FLAGS + ["--confirm-vehicle"],
            FLAGS + ["--command", "04"],
            FLAGS + ["--pid", "0C"],
            FLAGS + ["--port", "COM2"],
            FLAGS + ["--confirm"],
            FLAGS[:-1] + ["--confirm-v"],
        ):
            with self.subTest(flags=flags):
                self.assertEqual(cli("supported", *flags)[0], 2)
        self.assertEqual(cli("check", *FLAGS[2:])[0], 2)
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_invalid_selection_before_io(self):
        for profile, name, speed in (
            ("other", "COM12", 38400),
            ("kalina", "COM12\r04", 38400),
            ("logan", "loop://", 38400),
            ("logan", "COM12", 1),
        ):
            with self.assertRaises(UsbError):
                read_supported(
                    name, speed, profile, confirmed=True, vehicle_confirmed=True
                )
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_single_map_and_journal(self):
        code, out, err = cli("supported", *FLAGS)
        self.assertEqual((code, err), (0, ""))
        for expected in (
            "Renault Logan II",
            "ISO 15765-4",
            "7E8",
            "Обороты двигателя — заявлено",
            "05 0C 0D",
        ):
            self.assertIn(expected, out)
        self.assertEqual(self.dev.sent, SINGLE)
        self.assertEqual((self.dev.opened, self.dev.closed), (["COM12"], 1))
        (row,) = self.sessions()
        self.assertEqual(
            (row["profile"], row["source"], row["protocol"], row["status"]),
            ("logan", "usb", "6", "ok"),
        )
        events = json.loads(row["details"])["events"]
        self.assertEqual([x["request"] for x in events], SINGLE)
        block = events[7]["blocks"][0]
        self.assertEqual(
            (block["address"], block["mask"], block["pids"]),
            ("7E8", "08180000", ["05", "0C", "0D"]),
        )
        self.assertEqual(block["raw"], "7E8 06 41 00 08 18 00 00")
        self.assertNotIn("SECRET-ID", row["details"])
        self.assertNotIn("COM12", row["summary"])

    def test_disjoint_profiles_and_offline_history(self):
        self.assertIn("пока нет", last_session("logan"))
        self.assertFalse(self.log.exists())
        self.run_scan()
        self.dev.responses["0100"] = b"7EA 06 41 00 00 00 00 00"
        self.run_scan("kalina")
        self.load.reset_mock()
        logan = cli("last", "--profile", "logan")[1]
        kalina = cli("last", "--profile", "kalina")[1]
        self.assertIn("7E8", logan)
        self.assertNotIn("7EA", logan)
        self.assertIn("7EA", kalina)
        self.assertNotIn("7E8", kalina)
        self.assertIn("не заявлено", kalina)
        self.load.assert_not_called()

    def test_independent_blocks_and_conditional_continuations(self):
        self.dev.responses.update(
            {
                "0100": b"7E8 06 41 00 00 10 00 01\r7E9 06 41 00 08 00 00 00",
                "0120": b"7E8 06 41 20 80 00 00 01",
                "0140": b"7E8 06 41 40 00 00 00 02",
            }
        )
        result = self.run_scan()
        self.assertEqual(self.dev.sent, [*SINGLE[:-1], "0120", "0140", "ATPC"])
        a, b = result.split("Ответ 7E9")
        self.assertIn("Обороты двигателя — заявлено", a)
        self.assertIn("Обороты двигателя — не заявлено", b)
        self.assertIn("0120 · 21", a)
        self.assertIn("0140 · 5F", a)
        self.assertNotIn("0120", b)

    def test_maximum_eight_pages(self):
        for i in range(8):
            self.dev.responses[f"01{i * 32:02X}"] = (
                f"7E8 06 41 {i * 32:02X} 00 00 00 0{int(i < 7)}".encode()
            )
        self.run_scan()
        self.assertEqual(
            [q for q in self.dev.sent if q.startswith("01")],
            ["0100", "0120", "0140", "0160", "0180", "01A0", "01C0", "01E0"],
        )

    def test_anonymous_single_reply_is_not_assigned_an_address(self):
        self.dev.responses["0100"] = b"41 00 08 18 00 01"
        out = self.run_scan()
        self.assertIn("Адрес блока недоступен", out)
        self.assertIn("не проверен", out)
        self.assertEqual(self.dev.sent, SINGLE)
        self.assertIsNone(
            json.loads(self.sessions()[0]["details"])["events"][7]["blocks"][0][
                "address"
            ]
        )

    def test_bad_setup_or_adapter_report_prevents_vehicle_read(self):
        for command in SETUP:
            self.dev.sent.clear()
            self.dev.responses[command] = b"?"
            with self.subTest(command=command), self.assertRaises(UsbError):
                self.run_scan()
            self.assertEqual(self.dev.sent, SETUP[: SETUP.index(command) + 1])
            self.assertFalse(self.dev.is_open)
            self.dev.responses[command] = b"ELM327 v2.1" if command == "ATI" else b"OK"

    def test_no_response_no_retry_no_diagnosis(self):
        for raw, expected in (
            (None, "нет ответа"),
            (b"NO DATA", "Нет данных"),
            (b"UNABLE TO CONNECT", "не установил"),
            (b"7E8 06 41 00 FF", "формат"),
            (b"7E8 06 41 00 00 00 00 01\rPRIVATE-ID", "формат"),
            (b"A" * 2049, "длинный"),
        ):
            self.dev.sent.clear()
            self.dev.responses["0100"] = raw
            with self.subTest(raw=str(raw)[:18]):
                code, out, err = cli("supported", *FLAGS)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(expected, err)
                self.assertNotIn("PRIVATE-ID", err)
                self.assertNotIn("не заявлено", err)
                self.assertNotIn("Кодов нет", err)
                self.assertEqual(self.dev.sent, [*SETUP, "0100"])
                self.assertFalse(self.dev.is_open)
                row = self.sessions()[-1]
                self.assertEqual(row["status"], "error")
                self.assertNotIn("PRIVATE-ID", row["details"])

    def test_new_responder_does_not_inherit_results(self):
        self.dev.responses["0100"] = b"7E8 06 41 00 08 18 00 01"
        self.dev.responses["0120"] = b"7E9 06 41 20 40 00 00 01"
        with self.assertRaisesRegex(UsbError, "Состав"):
            self.run_scan()
        self.assertNotIn("0140", self.dev.sent)
        self.assertNotIn("7E9", last_session("logan"))
        self.assertFalse(self.dev.is_open)

    def test_journal_distinguishes_failures(self):
        for reply, status in (
            (None, "timeout"),
            (b"NO DATA", "nodata"),
            (b"UNABLE TO CONNECT", "unable"),
            (b"?", "unsupported"),
            (b"41 00 01", "broken"),
        ):
            self.dev.responses["0100"] = reply
            with self.subTest(status=status), self.assertRaises(UsbError):
                self.run_scan()
            events = json.loads(self.sessions()[-1]["details"])["events"]
            self.assertEqual(events[-1]["status"], status)
            self.assertEqual(events[-1]["request"], "0100")

    def test_unknown_or_wrong_protocol_stops_before_continuation(self):
        self.dev.responses["0100"] = b"7E8 06 41 00 08 18 00 01"
        for code in (b"A0", b"A7", b"?"):
            self.dev.sent.clear()
            self.dev.responses["ATDPN"] = code
            with self.assertRaises(UsbError):
                self.run_scan()
            self.assertEqual(self.dev.sent, SINGLE[:-1])
            self.assertIsNone(self.sessions()[-1]["protocol"])

    def test_abort_while_reading_and_unplug(self):
        stop = Event()
        self.dev.on_read = lambda: stop.set() if self.dev.sent[-1] == "0100" else None
        with self.assertRaisesRegex(UsbError, "отменена"):
            self.run_scan(cancel=stop)
        self.assertEqual(self.sessions()[-1]["status"], "cancelled")
        self.assertEqual(self.dev.sent, [*SETUP, "0100"])
        self.dev.on_read = None
        self.dev.responses["0100"] = OSError("PRIVATE-ID")
        with self.assertRaisesRegex(UsbError, "Сбой обмена"):
            self.run_scan()
        self.assertEqual(self.dev.closed, 2)
        self.assertNotIn("PRIVATE-ID", self.sessions()[-1]["details"])

    def test_close_failure_not_success(self):
        self.dev.close = Mock(side_effect=OSError("Private"))
        with self.assertRaises(CloseError):
            self.run_scan()
        self.assertEqual(self.sessions()[0]["status"], "error")
        self.assertNotIn("Порт закрыт", last_session("logan"))

    def test_foreign_db_not_modified_and_no_driver(self):
        with closing(sqlite3.connect(self.log)) as db:
            db.execute("CREATE TABLE unrelated(id)")
        before = self.log.read_bytes()
        with self.assertRaises(UsbError):
            self.run_scan()
        self.assertEqual(before, self.log.read_bytes())
        self.load.assert_not_called()


@unittest.skipIf(tk is None, "Нет Tkinter")
class EngineWindowTest(Base):
    def setUp(self):
        super().setUp()
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        root.withdraw()
        self.errors = []
        root.report_callback_exception = lambda t, e, tb: self.errors.append(e)
        self.lib = self.enterContext(closing(Library(self.dir / "training.sqlite3")))
        self.app = GarageApp(root, self.lib)
        self.addCleanup(self.app.close)
        self.confirm = self.enterContext(
            patch("garage.usb_ui.messagebox.askyesno", return_value=True)
        )
        self.app.drive.usb()
        self.ui = self.app.usb_dialog
        self.root = root
        self.wait()

    def wait(self):
        end = time.monotonic() + 4
        self.root.update()
        while self.ui.busy:
            self.assertLess(time.monotonic(), end)
            self.root.update()
            time.sleep(0.005)
        self.assertEqual(self.errors, [])

    def adapter(self):
        ui = self.ui
        ui.refresh.invoke()
        self.wait()
        ui.port.current(0)
        ui.baud.set("38400")
        ui.changed()
        ui.start.invoke()
        self.wait()
        self.assertEqual(self.dev.sent, ["ATI"])
        ui.to_vehicle.invoke()
        self.assertEqual(ui.profile.current(), -1)
        self.assertEqual(ui.read["state"], "disabled")
        ui.profile.current(1)
        ui.profile_changed()
        self.assertEqual(ui.read["state"], "normal")

    def test_history_does_not_load_driver(self):
        self.ui.to_vehicle.invoke()
        self.ui.profile.current(0)
        self.ui.profile_changed()
        self.assertEqual(self.ui.read["state"], "disabled")
        self.ui.last.invoke()
        self.wait()
        self.assertIn("пока нет", self.ui.result.get("1.0", "end"))
        self.load.assert_not_called()

    def test_no_second_consent_means_only_adapter_check(self):
        self.adapter()
        self.confirm.return_value = False
        self.ui.read.invoke()
        self.wait()
        self.assertEqual(self.confirm.call_count, 2)
        self.assertEqual(self.confirm.call_args.kwargs["default"], "no")
        for token in ("COM12", "38400", "Lada Kalina", "0100"):
            self.assertIn(token, self.confirm.call_args.args[1])
        self.assertEqual(self.dev.sent, ["ATI"])
        self.assertFalse(self.log.exists())

    def test_consent_consumed_and_simulator_untouched(self):
        changes = self.lib.db.total_changes
        self.adapter()
        self.ui.read.invoke()
        self.ui.read.invoke()
        self.wait()
        self.assertEqual(self.dev.sent, ["ATI", *SINGLE])
        self.assertEqual(self.dev.closed, 2)
        self.assertEqual(self.ui.read["state"], "disabled")
        self.assertIn("7E8", self.ui.result.get("1.0", "end"))
        self.assertEqual(self.sessions()[0]["profile"], "kalina")
        self.assertEqual(self.app.car.profile, "logan")
        self.assertEqual(changes, self.lib.db.total_changes)
        self.ui.profile.current(0)
        self.ui.profile_changed()
        self.assertNotIn("7E8", self.ui.result.get("1.0", "end"))

    def test_changed_device_needs_new_check(self):
        self.adapter()
        self.driver.ports.return_value[0].serial_number = "other"
        self.ui.read.invoke()
        self.wait()
        self.assertIn("изменилось", self.ui.result.get("1.0", "end"))
        self.assertEqual(self.dev.sent, ["ATI"])
        self.assertEqual(self.ui.read["state"], "disabled")

    def test_refresh_invalidates_previous_approval(self):
        self.adapter()
        self.ui.to_adapter.invoke()
        self.ui.refresh.invoke()
        self.wait()
        self.ui.to_vehicle.invoke()
        self.ui.profile.current(0)
        self.ui.profile_changed()
        self.assertEqual(self.ui.read["state"], "disabled")
        self.assertEqual(self.dev.sent, ["ATI"])
