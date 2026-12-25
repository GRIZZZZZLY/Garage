"""USB 0.7. Подмена модуля до получения списка, все устройства находятся в памяти."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import count
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from garage.__main__ import main
from garage.usb import CloseError, UsbError, available_ports, check_adapter


def entry(name, serial="PRIVATE-ID", vid=1234):
    return SimpleNamespace(device=name, vid=vid, pid=4321, serial_number=serial)


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = main(list(args))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class FakeDevice:
    """Сразу регистрируем любые действия, включая попытки лишней отправки."""

    def __init__(self):
        self.opened = []
        self.sent = []
        self.is_open = False
        self.closed = 0
        self.cleared = False
        self.parts = [b"ATI\r\r\nELM327 v1.5\r\n>"]

    def open(self):
        self.opened.append(self.port)
        self.is_open = True

    def reset_input_buffer(self):
        self.cleared = True

    def write(self, data):
        if not self.cleared or not self.is_open:
            raise AssertionError(
                "Перед записью нужно открыть канал и очистить старый ввод"
            )
        self.sent.append(data)
        return len(data)

    def read(self, size):
        if not self.is_open or size > 64:
            raise AssertionError("Чтение вне открытого сеанса или без ограничения")
        return self.parts.pop(0) if self.parts else b""

    def close(self):
        self.closed += 1
        self.is_open = False


class UsbTest(unittest.TestCase):
    def setUp(self):
        self.driver = Mock()
        self.load = self.enterContext(
            patch("garage.usb.import_module", return_value=self.driver)
        )
        self.driver.ports.return_value = [entry("COM2"), entry("COM12")]
        self.device = FakeDevice()
        self.driver.device.return_value = self.device
        # Время в тестах не зависит от реальной задержки драйвера.
        self.clock = self.enterContext(
            patch("garage.usb.monotonic", side_effect=count(0, 0.02))
        )

    def probe(self, name="COM12", **kwargs):
        return check_adapter(name, 38400, confirmed=True, **kwargs)

    def test_listing_opens_nothing_and_hides_serial_numbers(self):
        self.driver.ports.return_value += [
            entry("COM4", vid=None),
            entry("COM3"),
            entry("COM3"),
            entry("COM0"),
            entry("COM7\r"),
            entry("loop://"),
            entry("other"),
        ]
        self.assertEqual(cli("usb", "list"), (0, "COM2\nCOM12\n", ""))
        self.assertNotIn("PRIVATE-ID", repr(available_ports()))
        self.driver.device.assert_not_called()

    def test_no_ports_and_discovery_failure(self):
        self.driver.ports.return_value = []
        self.assertIn("не найдены", cli("usb", "list")[1])
        self.driver.ports.side_effect = OSError("PRIVATE-ID")
        code, out, err = cli("usb", "list")
        self.assertEqual((code, out), (1, ""))
        self.assertNotIn("PRIVATE-ID", err)
        self.driver.device.assert_not_called()

    def test_missing_dependency_is_optional(self):
        self.load.side_effect = ImportError
        self.assertIn("pySerial 3.5", cli("usb", "list")[2])
        self.assertEqual(
            cli("usb", "check", "--port", "COM2", "--baud", "38400", "--confirm")[0], 1
        )
        path = Path(__file__).resolve().parents[1] / "examples/logan-ok.json"
        self.assertEqual(cli("replay", str(path))[0], 0)
        self.driver.device.assert_not_called()

    def test_reject_ambiguous_or_unconfirmed_cli_before_driver_load(self):
        flags = ["--port", "COM2", "--baud", "38400", "--confirm"]
        for invalid in (
            flags[:-1],
            flags[2:],
            flags[:2] + flags[-1:],
            flags + flags[:2],
            flags + ["--baud", "9600"],
            flags + ["--confirm"],
            flags + ["--command", "04"],
            flags + ["--auto"],
            flags[:-1] + ["--conf"],
            ["--port", "COM2", "--baud", "0", "--confirm"],
        ):
            with self.subTest(invalid=invalid):
                self.assertEqual(cli("usb", "check", *invalid)[0], 2)
        self.load.assert_not_called()

    def test_reject_unconfirmed_and_unsafe_names_before_driver_load(self):
        for flag in (None, 1, "true", False):
            with self.assertRaises(UsbError):
                check_adapter("COM2", 38400, confirmed=flag)
        for name in (
            None,
            "",
            "COM0",
            "com12",
            "COM 2",
            "COM12 ",
            "COM2\r04",
            "COM２",
            "COM2.json",
            r"\\.\COM2",
            "loop://",
            "socket://host:90",
            "rfc2217://host:23",
            "/dev/../ttyUSB0",
            "/dev/tty",
            "/dev/null",
        ):
            with self.subTest(name=name), self.assertRaises(UsbError):
                self.probe(name)
        for baud in (0, -1, True, "38400", 38400.0, 12345):
            with self.assertRaises(UsbError):
                check_adapter("COM2", baud, confirmed=True)
        self.load.assert_not_called()

    def test_disappeared_or_replaced_device(self):
        selected = available_ports()[1]
        for entries in (
            [],
            [entry("COM2")],
            [entry("COM12", "other")],
            [entry("COM12", vid=None)],
        ):
            self.driver.ports.return_value = entries
            with self.subTest(entries=entries), self.assertRaises(UsbError):
                self.probe(selected)
        self.driver.device.assert_not_called()

    def test_one_selected_port_only_ati_and_close(self):
        code, out, err = cli(
            "usb", "check", "--port", "COM12", "--baud", "57600", "--confirm"
        )
        self.assertEqual((code, err), (0, ""))
        self.assertIn("ELM327 v1.5", out)
        self.assertIn("Порт закрыт", out)
        self.assertNotIn("PRIVATE-ID", out)
        self.driver.device.assert_called_once_with(57600)
        self.assertEqual(self.device.opened, ["COM12"])
        self.assertEqual(self.device.sent, [b"ATI\r"])
        self.assertFalse(self.device.dtr or self.device.rts or self.device.is_open)
        self.assertEqual(self.device.closed, 1)

    def test_echo_fragmentation_and_no_echo(self):
        for raw in (
            b"ELM327 v1.4b\r>",
            b"\r\nAT I\rELM327 V1.4b\r\n>",
            b"ATI\r\rELM327V1.4b\r>",
        ):
            self.device.parts = [bytes([byte]) for byte in raw]
            with self.subTest(raw=raw):
                self.assertIn("ELM327 v1.4b", self.probe())
                self.assertFalse(self.device.is_open)

    def test_invalid_or_private_responses_never_exported(self):
        for raw in (
            b"?",
            b"NO DATA",
            b"OK",
            b"41 0C 17 70",
            b"ELM327",
            b"ELM327 v1.5\r04",
            b"ELM327 v2.1>04",
            b"ELM327 v2.1\x00",
            b"\xff",
            b"PRIVATE-ID",
            b"",
        ):
            self.device.parts = [raw + b"\r>"]
            with self.subTest(raw=raw), self.assertRaises(UsbError) as error:
                self.probe()
            self.assertNotIn("PRIVATE-ID", str(error.exception))
            self.assertFalse(self.device.is_open)

    def test_no_reply_incomplete_or_unbounded(self):
        for parts, reason in (
            ([], "нет ответа"),
            ([b"ELM327 v1.5\r"], "Нет приглашения"),
            ([b"x" * 64] * 5, "слишком длинный"),
        ):
            self.device.parts = parts
            with self.subTest(reason=reason), self.assertRaisesRegex(UsbError, reason):
                self.probe()
            self.assertFalse(self.device.is_open)
        self.assertEqual(self.device.sent, [b"ATI\r"] * 3)
        self.assertEqual(self.device.closed, 3)

    def test_late_prompt_is_not_success(self):
        self.clock.side_effect = [0, 0.1, 2.1]
        with self.assertRaises(UsbError):
            self.probe()
        self.assertFalse(self.device.is_open)

    def test_port_busy_no_retry_or_fallback(self):
        self.device.open = Mock(side_effect=PermissionError("PRIVATE-ID"))
        with self.assertRaisesRegex(UsbError, "занят") as err:
            self.probe()
        self.assertNotIn("PRIVATE-ID", str(err.exception))
        self.device.open.assert_called_once()
        self.assertEqual(self.device.sent, [])
        self.assertEqual(self.device.closed, 1)

    def test_partial_write_and_disconnect_close_without_retry(self):
        for method, effect in (
            ("write", 2),
            ("write", TimeoutError()),
            ("read", OSError()),
            ("reset_input_buffer", OSError()),
        ):
            device = FakeDevice()
            self.driver.device.return_value = device
            action = Mock(side_effect=[effect])
            setattr(device, method, action)
            with self.subTest(method=method), self.assertRaises(UsbError):
                self.probe()
            action.assert_called_once()
            self.assertEqual((device.closed, device.is_open), (1, False))

    def test_cancel_before_open_before_write_and_during_read(self):
        cancel = Event()
        cancel.set()
        with self.assertRaises(UsbError):
            self.probe(cancel=cancel)
        self.load.assert_not_called()
        cancel.clear()
        with patch.object(self.device, "reset_input_buffer", side_effect=cancel.set):
            with self.assertRaisesRegex(UsbError, "отменена"):
                self.probe(cancel=cancel)
        self.assertEqual(self.device.sent, [])
        cancel.clear()
        with patch.object(self.device, "read", side_effect=lambda n: cancel.set()):
            with self.assertRaisesRegex(UsbError, "отменена"):
                self.probe(cancel=cancel)
        self.assertEqual(self.device.closed, 2)
        self.assertFalse(self.device.is_open)

    def test_interruption_closes_and_bad_close_prevents_success(self):
        with patch.object(self.device, "read", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.probe()
        self.assertEqual(self.device.closed, 1)
        for effect in (OSError("PRIVATE-ID"), None):
            self.device.parts = [b"ELM327 v1.5\r>"]
            with patch.object(self.device, "close", side_effect=effect):
                with self.assertRaises(CloseError):
                    self.probe()
