"""Проверка разрешённых чтений Garage 3.3. Только подменный драйвер."""

import json
from itertools import count
from threading import Event
from unittest.mock import patch
import unittest

from garage import series as s, readiness as r, engine, history, brief
from garage.usb import UsbError
from garage.pids import parse_pages

if __package__:
    from .test_inspection import Base
else:
    from test_inspection import Base


class Decoders(unittest.TestCase):
    def test_allowed(self):
        self.assertEqual(
            set(s._WIRE.values()),
            {
                (q + "\r").encode()
                for q in (
                    "0101",
                    "0103",
                    "0104",
                    "0105",
                    "0106",
                    "0107",
                    "010B",
                    "010C",
                    "010D",
                    "010F",
                    "0110",
                    "0111",
                    "011F",
                    "0142",
                )
            },
        )
        self.assertEqual(s.selected(None), (12, 5, 13, 66, 6, 7, 4, 15))
        for selection in (
            [],
            [True],
            [2],
            [32],
            ["04"],
            [0xFF],
            ["0101"],
            [4, 6, "03"],
        ):
            with self.assertRaises(UsbError):
                s.selected(selection)
        pages = parse_pages(0, ["7E8 06 41 00 80 20 00 02", "7E9 06 41 00 00 10 00 00"])
        self.assertEqual(
            s.plan(pages, (1, 11, 12, 17, 31)),
            {1: {"7E8"}, 11: {"7E8"}, 12: {"7E9"}, 31: {"7E8"}},
        )

    def test_new_wire_restricted(self):
        from unittest.mock import Mock

        dev = Mock()
        cancel = Event()
        for pid in (True, 4.0, 2, 0x14, "03", "04\r", 0x27):
            with self.assertRaises(UsbError):
                s.sample(dev, "6", cancel, pid, {"7E8"})
        cancel.set()
        with self.assertRaises(UsbError):
            s.sample(dev, "6", cancel, 1, {"7E8"})
        dev.write.assert_not_called()

    def test_formulas_and_lengths(self):
        for pid, payload, result in [
            (11, "65", 101),
            (17, "FF", 100),
            (17, "33", 20),
            (16, "04 D2", 12.34),
            (31, "0E 10", 3600),
            (3, "02 01", 513),
            (1, "81 07 05 04", 0x81070504),
        ]:
            data = f"41 {pid:02X} {payload}"
            line = f"7E8 {len(data.split()):02X} " + data
            self.assertEqual(
                s.decode(pid, "6", [line], {"7E8", "7E9"}), {"7E8": result, "7E9": None}
            )
            for bad in (data[:-3], data + " 00"):
                with self.assertRaises(UsbError):
                    s.decode(pid, "6", [f"7E8 {len(bad.split()):02X} " + bad], {"7E8"})
            with self.assertRaises(UsbError):
                s.decode(pid, "6", [line, line], {"7E8"})
        with self.assertRaises(UsbError):
            s.decode(3, "6", ["7E8 04 41 03 03 00"], {"7E8"})
        self.assertIn("прогрев", r.fuel(513))
        self.assertIn("кислорода", r.fuel(513))

    def test_G30(self):
        petrol = r.decode(0x82170504)
        self.assertTrue(petrol.lamp)
        self.assertEqual(petrol.count, 2)
        self.assertEqual(petrol.progress, "Завершено 3 из 5")
        tests = dict(petrol.tests)
        self.assertEqual(tests["Катализатор"], r.DONE)
        self.assertEqual(tests["Улавливание паров топлива"], r.PENDING)
        self.assertEqual(tests["Подогрев катализатора"], r.UNSUPPORTED)
        diesel = r.decode(0x000B5E4A)
        self.assertFalse(diesel.lamp)
        self.assertEqual(diesel.progress, "Завершено 2 из 5")
        self.assertEqual(dict(diesel.tests)["Давление наддува"], r.PENDING)
        self.assertNotIn("Катализатор", dict(diesel.tests))
        self.assertEqual(len(diesel.tests), 9)
        self.assertEqual(r.decode(0).progress, "Нет заявленных самотестов")
        self.assertEqual(s.decode(1, "6", ["NO DATA"], {"7E8"}), {"7E8": None})


class Monitor(Base):
    def record(self, parameters=(12, 11, 1), **kwargs):
        self.dev.responses.update(
            {
                "0100": b"7E8 06 41 00 80 30 04 00\r7E9 06 41 00 00 10 00 00",
                "0101": b"7E8 06 41 01 81 07 05 04",
                "010B": b"7E8 03 41 0B 65",
            }
        )
        return engine.read_monitor(
            "COM12",
            38400,
            confirmed=True,
            vehicle_confirmed=True,
            monitor_confirmed=True,
            parameters=parameters,
            **kwargs,
        )

    def test_G29(self):
        cancel = Event()
        cap = s.Capture()

        # Отсчёт часов меняется на каждой проверке времени и при установке метки.
        def step(dt):
            self.assertGreaterEqual(dt, 0.25)
            n = self.dev.sent.count("010C")
            self.dev.responses["010C"] = (
                b"7E8 04 41 0C 17 70"
                if n == 1
                else b"7E8 04 41 0C 17 70\r7E9 04 41 0C 0F A0"
            )
            if n == 1 and not cap.marks:
                self.assertTrue(cap.mark())
            if n == 3:
                cancel.set()
            return cancel.is_set()

        with (
            patch("garage.series.monotonic", side_effect=count(0, 0.75)),
            patch.object(cancel, "wait", side_effect=step),
        ):
            item = self.record(cancel=cancel, capture=cap, keep_partial=True)
        self.assertEqual(
            self.dev.sent[self.dev.sent.index("ATDPN") + 1 :],
            ["0101", "010C", "010B", "010C", "010B", "010C"],
        )
        self.assertFalse(self.dev.is_open)
        self.assertFalse(cap.mark())
        self.assertEqual(item.status, "cancelled")
        stored = json.loads(self.sessions()[0]["details"])
        self.assertEqual(stored["trace"], item.trace)
        doc = s.trace_document(item.protocol, item.trace, item.marks)
        self.assertEqual(len(item.marks), 1)
        x = s.measured(item.trace, "6", "7E8", 12)
        y = s.measured(item.trace, "6", "7E9", 12)
        self.assertEqual(y, [(3, 1000), (6.75, None), (9.75, 1000)])
        self.assertAlmostEqual(s.rate(x), 2 / 6.75)
        self.assertAlmostEqual(s.rate(y), 1 / 6.75)
        self.assertEqual(s.stats([v for t, v in y]), (1000, 1000, 1000, 1))
        self.assertFalse(s.measured(item.trace, "6", "7E9", 11))
        with self.assertRaises(UsbError):
            s.segment(doc, 10, 5)
        for part in (s.segment(doc, 3, 7), doc):
            path = self.dir / f"{len(part['points'])}.json"
            s.save_trace(path, part)
            self.assertEqual(
                s.check_trace(json.loads(path.read_text(encoding="utf-8"))), part
            )
        s.save_trace(self.dir / "out.csv", doc)
        csv = (self.dir / "out.csv").read_text(encoding="utf-8-sig")
        self.assertIn("6.75;7E9;0C;Обороты;об/мин;", csv)
        self.assertIn("Заметил проблему", csv)
        self.assertIn("Лампа неисправности", csv)
        doc["points"][3]["values"].pop("7E9")
        with self.assertRaises(UsbError):
            s.check_trace(doc)

    def test_no_read_before_consent(self):
        for options in (
            {"duration": 0},
            {"duration": 601},
            {"duration": True},
            {"parameters": (255,)},
            {"parameters": ()},
        ):
            with self.assertRaises(UsbError):
                self.record(**options)
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_disconnect(self):
        self.dev.responses["010C"] = OSError("model")
        with patch("garage.series.sleep"):
            item = self.record(keep_partial=True)
        self.assertEqual(item.status, "error")
        self.assertEqual([x["pid"] for x in item.trace], [1])
        self.assertEqual(self.dev.sent[-1], "010C")
        self.assertFalse(self.dev.is_open)
        self.assertEqual(self.sessions()[0]["status"], "error")

    def test_all_new(self):
        self.dev.responses.update(
            {
                "0100": b"7E8 06 41 00 A0 21 80 02",
                "0101": b"7E8 06 41 01 00 0B 40 00",
                "0103": b"7E8 04 41 03 02 00",
                "010B": b"7E8 03 41 0B 28",
                "0110": b"7E8 04 41 10 04 D2",
                "0111": b"7E8 03 41 11 33",
                "011F": b"7E8 04 41 1F 00 19",
            }
        )
        with (
            patch("garage.series.monotonic", side_effect=count(0, 0.5)),
            patch("garage.series.sleep"),
        ):
            item = engine.read_monitor(
                "COM12",
                38400,
                confirmed=True,
                vehicle_confirmed=True,
                monitor_confirmed=True,
                parameters=s.PIDS,
                duration=8,
            )
        self.assertEqual({x["pid"] for x in item.trace}, {1, 3, 11, 16, 17, 31})
        self.assertEqual(self.dev.sent.count("0101"), 1)
        from garage.capabilities import capabilities

        rows = {c.key: c for c in capabilities(record=self.sessions()[0])}
        self.assertIn("кислорода", rows["PID 03"].value)
        self.assertIn("12,34", rows["PID 10"].value)
        self.assertIn("Лампа", rows["PID 01"].value)
        self.assertEqual(rows["PID 0C"].state, "Не заявлено этим блоком")

    def test_readiness_and_history(self):
        self.dev.responses["0100"] = (
            b"7E8 06 41 00 88 18 00 01\r7E9 06 41 00 80 08 00 00"
        )

        def read(consent):
            engine.read_vehicle(
                "COM12",
                38400,
                confirmed=True,
                vehicle_confirmed=True,
                basic_confirmed=True,
                self_tests=consent,
            )
            return history.catalog()[1][0]

        self.assertNotIn("0101", read(False).result.blocks[0].fields)
        self.assertNotIn("0101", self.dev.sent)
        self.dev.responses["0101"] = (
            b"7E8 06 41 01 82 17 05 04\r7E9 06 41 01 00 0B 5E 4A"
        )
        item = read(True)
        self.assertEqual(self.dev.sent[-2:], ["0101", "ATPC"])
        self.assertEqual(item.result.at("7E8").get("0101").value.count, 2)
        self.assertEqual(item.result.at("7E9").get("0101").value.count, 0)
        self.assertIn("Давление наддува", brief.report(item, True))
        self.assertIn("Завершено 3 из 5", brief.report(item))
        self.assertIn("Завершено 2 из 5", brief.report(item))
        self.dev.responses["0101"] = b"NO DATA"
        missing = read(True)
        self.assertEqual(missing.result.at("7E9").get("0101").status, "missing")
        self.assertNotIn("Завершено", brief.report(missing))
        self.dev.responses["0100"] = (
            b"7E8 06 41 00 08 18 00 01\r7E9 06 41 00 00 08 00 00"
        )
        no = read(True)
        self.assertEqual(no.result.at("7E8").get("0101").status, "unsupported")
        self.assertEqual(self.dev.sent.count("0101"), 2)
