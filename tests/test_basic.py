"""Проверки 0.9 с подменой модуля USB до выбора порта."""

import json
import unittest
from threading import Event
from unittest.mock import patch

from garage.engine import Session, _ask, read_basic
from garage.engine_log import last_session
from garage.library import ROOT
from garage.usb import CloseError, UsbError
from garage.usb_report import export_last, replay

if __package__:
    from . import test_engine as previous, test_obd
else:
    import test_engine as previous
    import test_obd

SAMPLE = ROOT / "qa" / "obd-sample.json"
FLAGS = [*previous.FLAGS, "--confirm-read"]
START = [*previous.SETUP, "0100", "ATDPN"]
READS = [
    "010C",
    "0105",
    "010D",
    "03",
    "07",
    "0A",
    "020000",
    "020200",
    "020C00",
    "020500",
    "020D00",
]


def responses(model):
    doc = json.loads(SAMPLE.read_text(encoding="utf-8"))
    model.responses["0100"] = "\r".join(doc["support"]).encode()
    for entry in doc["responses"]:
        model.responses[entry["request"]] = "\r".join(entry["reply"]).encode()


class BasicTest(previous.Base):
    def setUp(self):
        super().setUp()
        responses(self.dev)

    def scan(self, profile="logan", **kwargs):
        return read_basic(
            "COM12",
            38400,
            profile,
            confirmed=True,
            vehicle_confirmed=True,
            basic_confirmed=True,
            **kwargs,
        )

    def test_explicit_consent_before_any_io(self):
        for a, b, c in (
            (True, True, False),
            (False, True, True),
            (True, False, True),
            (True, True, 1),
        ):
            with self.assertRaises(UsbError):
                read_basic(
                    "COM12",
                    38400,
                    "logan",
                    confirmed=a,
                    vehicle_confirmed=b,
                    basic_confirmed=c,
                )
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_cli_no_inherited_consent_or_extra_args(self):
        for flags in (
            FLAGS[:-1],
            FLAGS[:-2] + FLAGS[-1:],
            FLAGS[2:],
            FLAGS + ["--pid", "04"],
            FLAGS + ["--confirm-read"],
            FLAGS + ["--port", "COM1"],
            FLAGS[:-1] + ["--confirm-r"],
        ):
            self.assertEqual(previous.cli("read", *flags)[0], 2)
        self.assertEqual(previous.cli("supported", *FLAGS)[0], 2)
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_guard_does_not_allow_earlier_or_extra_commands(self):
        session = Session("logan", basic=True)
        for command in (*READS, "04", "03\r04", "09", "0101", "020201", "ATPC", ""):
            with self.assertRaises(UsbError):
                _ask(self.dev, session, command, None)
        self.assertEqual(self.dev.sent, [])

    def test_cli_full_read_and_saved_details(self):
        code, out, err = previous.cli("read", *FLAGS)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.dev.sent, [*START, *READS, "ATPC"])
        self.assertEqual((self.dev.opened, self.dev.closed), (["COM12"], 1))
        first, second = out.split("Ответ 7E9")
        for text in (
            "1500 об/мин",
            "76 °C",
            "0 км/ч",
            "P0301",
            "P0133",
            "Стоп-кадр № 0",
            "2000 об/мин",
            "90 °C",
            "45 км/ч",
        ):
            self.assertIn(text, first)
        self.assertNotIn("P0301", second)
        self.assertIn("стоп-кадр не сохранён", second)
        (row,) = self.sessions()
        self.assertEqual(
            (row["source"], row["profile"], row["status"]), ("usb", "logan", "ok")
        )
        info = json.loads(row["details"])
        self.assertEqual(info["kind"], "basic")
        self.assertTrue(all(e["time"] for e in info["events"]))
        data = {e["request"]: e for e in info["events"]}
        rpm = data["010C"]["blocks"][0]
        self.assertEqual(
            (rpm["value"], rpm["unit"], rpm["address"]), (1500, "об/мин", "7E8")
        )
        self.assertIn("17 70", rpm["raw"][0])
        self.assertEqual(data["020C00"]["blocks"][0]["value"], 2000)
        self.assertIn("P0301", last_session("logan"))
        self.assertNotIn("P0301", last_session("kalina"))

    def test_current_and_freeze_use_different_masks(self):
        self.dev.responses.update(
            {
                "0100": b"7E8 06 41 00 00 10 00 00",
                "03": b"7E8 02 43 00",
                "07": b"7E8 02 47 00",
                "0A": b"7E8 02 4A 00",
                "020000": b"7E8 07 42 00 00 48 00 00 00",
                "020200": b"7E8 05 42 02 00 01 33",
            }
        )
        result = self.scan()
        self.assertEqual(
            self.dev.sent,
            [*START, "010C", "03", "07", "0A", "020000", "020200", "020500", "ATPC"],
        )
        self.assertIn("90 °C", result)
        self.assertNotIn("76 °C", result)

    def test_no_frame_no_more_queries(self):
        self.dev.responses["020200"] = b"7E8 05 42 02 00 00 00\r7E9 05 42 02 00 00 00"
        result = self.scan()
        self.assertEqual(result.count("стоп-кадр не сохранён"), 2)
        self.assertEqual(self.dev.sent[-2:], ["020200", "ATPC"])

    def test_no_data_empty_and_rejected_are_distinct(self):
        self.dev.responses.update(
            {
                "03": b"NO DATA",
                "07": b"7E8 02 47 00",
                "0A": b"7E8 03 7F 0A 11",
                "020000": b"NO DATA",
            }
        )
        result = self.scan()
        self.assertEqual(self.sessions()[0]["status"], "partial")
        self.assertEqual(result.count("кодов нет"), 1)
        for text in ("нет ответа этого блока", "отклонил", "нет данных (NO DATA)"):
            self.assertIn(text, result)
        self.assertNotIn("стоп-кадр не сохранён", result)
        self.assertNotIn("020200", self.dev.sent)

    def test_zero_mask_no_current_or_freeze(self):
        self.dev.responses["0100"] = b"7E8 06 41 00 00 00 00 00"
        for q in ("03", "07", "0A"):
            self.dev.responses[q] = b"NO DATA"
        self.dev.responses["020000"] = b"7E8 07 42 00 00 00 00 00 00"
        result = self.scan()
        self.assertEqual(self.dev.sent, [*START, "03", "07", "0A", "020000", "ATPC"])
        self.assertIn("Наличие кадра неизвестно", result)

    def test_stop_on_missing_address_or_protocol(self):
        for raw in (b"41 00 08 18 00 00", b"18 DA F1 10 06 41 00 08 18 00 00"):
            self.dev.sent.clear()
            self.dev.responses["0100"] = raw
            with self.assertRaises(UsbError):
                self.scan()
            self.assertEqual(self.dev.sent, START)

    def test_bad_reply_stops_and_keeps_received_data(self):
        for raw in (
            None,
            b"7EA 02 43 00",
            b"7E8 02 43 01",
            b"7E8 02 43 00\rNO DATA",
            b"CAN ERROR",
            b"PRIVATE-ID",
            OSError("PRIVATE-ID"),
        ):
            self.dev.sent.clear()
            self.dev.responses["03"] = raw
            code, out, err = previous.cli("read", *FLAGS)
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(self.dev.sent, [*START, *READS[:4]])
            self.assertFalse(self.dev.is_open)
            self.assertIn("1500 об/мин", err)
            self.assertNotIn("кодов нет", err)
            self.assertNotIn("PRIVATE-ID", self.sessions()[-1]["details"] + err)
            self.assertEqual(self.sessions()[-1]["status"], "error")

    def test_loss_of_next_frame_stops_sequence(self):
        self.dev.responses["03"] = b"7E8 10 08 43 03 03 01 52 34"
        with self.assertRaises(UsbError):
            self.scan()
        self.assertEqual(self.dev.sent[-1], "03")
        self.assertEqual(
            json.loads(self.sessions()[0]["details"])["events"][-1]["status"], "broken"
        )

    def test_abort_during_read_closes_port(self):
        stop = Event()
        self.dev.on_read = lambda: stop.set() if self.dev.sent[-1] == "07" else None
        with self.assertRaises(UsbError):
            self.scan(cancel=stop)
        self.assertEqual((self.dev.sent[-1], self.dev.closed), ("07", 1))
        self.assertEqual(self.sessions()[0]["status"], "cancelled")

    def test_failed_close_does_not_say_success(self):
        with (
            patch.object(self.dev, "close", side_effect=OSError()),
            self.assertRaises(CloseError),
        ):
            self.scan()
        self.assertNotIn("Порт закрыт", last_session("logan"))
        self.assertEqual(self.sessions()[0]["status"], "error")

    def test_kline_full_read(self):
        for q, reply in {
            "0100": "41 00 08 18 00 00",
            "010C": "41 0C 17 70",
            "0105": "41 05 74",
            "010D": "41 0D 00",
            "03": "43 03 01 00 00 00 00",
            "07": "47 00 00 00 00 00 00",
            "020000": "42 00 00 40 10 00 00",
            "020200": "42 02 00 03 01",
            "020C00": "42 0C 00 1F 40",
        }.items():
            self.dev.responses[q] = test_obd.kline(reply, "4").encode()
        self.dev.responses.update({"ATDPN": b"A4", "0A": b"NO DATA"})
        out = self.scan("kalina")
        self.assertIn("ISO 14230-4", out)
        self.assertIn("P0301", out)
        self.assertIn("2000 об/мин", out)
        self.assertNotIn("020500", self.dev.sent)

    def test_offline_export_and_recalculation(self):
        self.scan()
        self.load.reset_mock()
        code, _, err = previous.cli(
            "export", "--profile", "logan", "--output", str(self.dir)
        )
        self.assertEqual((code, err), (0, ""))
        (folder,) = self.dir.glob("Garage-logan-*")
        path = folder / "record.json"
        report = (folder / "report.html").read_text(encoding="utf-8")
        raw = path.read_text(encoding="utf-8")
        for private in (
            "COM12",
            "SECRET-ID",
            "ELM327 v1.5",
            "ATDPN",
            "<script",
            "http:",
            "https:",
        ):
            self.assertNotIn(private, raw + report)
        self.assertNotIn(self.sessions()[0]["started"], raw)
        self.assertNotIn("1500", raw)
        self.assertIn("P0301", report)
        self.assertIn("1500 об/мин", replay(path))
        path.write_text(raw.replace("17 70", "0F A0"), encoding="utf-8")
        self.assertIn("1000 об/мин", replay(path))
        export_last("logan", self.dir)
        self.assertEqual(len(list(self.dir.glob("Garage-logan-*"))), 2)
        self.load.assert_not_called()

    def test_error_export_does_not_invent_complete_scan(self):
        self.dev.responses["07"] = None
        with self.assertRaises(UsbError):
            self.scan()
        export_last("logan", self.dir)
        (path,) = self.dir.glob("Garage-logan-*/record.json")
        text = replay(path)
        self.assertIn("Сеанс прерван", text)
        self.assertIn("Истекло время ожидания ответа · 07", text)
        self.assertIn("P0301", text)
        self.assertIn("07  Ожидающие подтверждения — не проверено", text)

    def test_no_export_for_other_profile_or_map_only(self):
        self.dev.responses["0120"] = b"7E8 06 41 20 80 00 00 00"
        self.run_scan()
        for profile in ("logan", "kalina"):
            with self.assertRaises(UsbError):
                export_last(profile, self.dir)
        self.assertEqual(list(self.dir.glob("Garage-*")), [])

    def test_fixture_never_opens_driver_or_creates_db(self):
        code, out, err = previous.cli("replay", str(SAMPLE))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("УЧЕБНЫЕ ДАННЫЕ", out)
        self.assertIn("P0301", out)
        self.assertFalse(self.log.exists())
        self.load.assert_not_called()

    def test_untrusted_files_cannot_request_actions(self):
        data = SAMPLE.read_text(encoding="utf-8")
        file = self.dir / "invalid.json"
        for old, new in (
            ("010C", "04"),
            ("010C", "03"),
            ("7E8 04", "7EE 04"),
            ("fixture", "unconfirmed"),
            ("17 70", "GG GG"),
            ("logan", "unknown"),
            ("0.9", "<html>"),
            ("42 02 00", "42 02 01"),
            ('"responses": [', '"extra": 0,"responses": ['),
        ):
            file.write_text(data.replace(old, new), encoding="utf-8")
            self.assertEqual(previous.cli("replay", str(file))[0], 1)
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())


@unittest.skipIf(previous.tk is None, "Нет Tkinter")
class BasicWindowTest(unittest.TestCase):
    def setUp(self):
        self.window = previous.EngineWindowTest()
        self.addCleanup(self.window.doCleanups)
        self.window.setUp()
        self.ui = self.window.ui
        self.confirm = self.window.confirm
        self.dev = self.window.dev
        self.dir = self.window.dir
        self.log = self.window.log
        self.load = self.window.load
        self.sessions = self.window.sessions
        self.adapter = self.window.adapter
        self.wait = self.window.wait
        responses(self.dev)

    def test_decline_stops_after_ati(self):
        self.adapter()
        self.confirm.return_value = False
        self.ui.basic.invoke()
        self.wait()
        self.assertEqual(self.confirm.call_args.kwargs["default"], "no")
        for token in ("Lada Kalina", "COM12", "38400", "03", "07", "0A", "стоп-кадр"):
            self.assertIn(token, self.confirm.call_args.args[1])
        self.assertEqual(self.dev.sent, ["ATI"])
        self.assertFalse(self.log.exists())

    def test_single_use_and_export_without_second_connection(self):
        self.adapter()
        old = self.window.lib.db.total_changes
        self.ui.basic.invoke()
        self.ui.basic.invoke()
        self.wait()
        self.assertEqual(self.dev.sent, ["ATI", *START, *READS, "ATPC"])
        self.assertIn("P0301", self.ui.result.get("1.0", "end"))
        self.assertEqual(self.ui.basic["state"], "disabled")
        self.assertEqual(self.ui.read["state"], "disabled")
        self.assertEqual(self.sessions()[0]["profile"], "kalina")
        self.assertEqual(self.window.lib.db.total_changes, old)
        self.load.reset_mock()
        with patch("garage.usb_ui.filedialog.askdirectory", return_value=str(self.dir)):
            self.ui.export.invoke()
            self.wait()
        self.assertEqual(len(list(self.dir.glob("Garage-kalina-*/record.json"))), 1)
        self.load.assert_not_called()
