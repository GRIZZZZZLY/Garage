"""G61. Модель драйвера с точными байтами и раздельными часами."""

from dataclasses import replace
from threading import Event
from unittest.mock import patch

from garage import (
    adapter_check as meter,
    adapter_store as store,
    adapter_report as report,
)
from garage import engine, series, usb, diagnostic_log, engine_log
from garage.pids import parse_pages

if __package__:
    from . import test_engine as previous, test_basic
else:
    import test_engine as previous
    import test_basic

MAP11 = b"7E8 06 41 00 08 18 00 00"
RPM11 = b"7E8 04 41 0C 17 70"
MAP29 = b"18 DA F1 10 06 41 00 08 18 00 00"
RPM29 = b"18 DA F1 10 04 41 0C 17 70"
KWP = b"86 F1 10 41 00 08 18 00 00 E8"
SAMPLES = {
    "6": (MAP11, RPM11),
    "8": (MAP11, RPM11),
    "7": (MAP29, RPM29),
    "9": (MAP29, RPM29),
    "3": (b"48 6B 10 41 00 08 18 00 00 24", b"48 6B 10 41 0C 17 70 97"),
    "4": (KWP, b"84 F1 10 41 0C 17 70 59"),
    "5": (KWP, b"84 F1 10 41 0C 17 70 59"),
}
INFO = [b"ATI\r", b"ATRV\r", b"ATDPN\r"]


class Wire(previous.Model):
    def __init__(self):
        super().__init__()
        self.responses["ATRV"] = b"12.4V"
        self.bytes = []
        self.issue = ""
        self.now = 0
        self.buffered = False

    def write(self, data):
        self.bytes.append(data)
        n = super().write(data)
        if data == b"ATRV\r":
            if self.issue == "prompt":
                self.buffer = self.buffer[:-1]
            if self.issue == "write":
                return 1
        return n

    def read(self, size):
        if size != 64:
            raise AssertionError("Изменился размер порции")
        if self.on_read:
            self.on_read()
        self.now += 0.1 if self.buffered and len(self.buffer) < size else 0.05
        data, self.buffer = self.buffer[:size], self.buffer[size:]
        return data


class Checks(previous.Base):
    def setUp(self):
        super().setUp()
        self.dev = Wire()
        self.driver.device.return_value = self.dev
        self.port = usb.available_ports()[0]
        self.enterContext(patch.object(meter, "monotonic", lambda: self.dev.now))

    def observe(self, mode, fn):
        self.c = meter.Check(mode, 38400, "model")
        return store.record(self.c, fn)

    def info(self, cancel=None):
        return self.observe(
            "info",
            lambda: usb.inspect_adapter(
                self.port, 38400, confirmed=True, cancel=cancel
            ),
        )

    def scan(self):
        return self.observe(
            "supported",
            lambda: engine.read_supported(
                self.port,
                38400,
                confirmed=True,
                vehicle_confirmed=True,
                return_session=True,
            ),
        )

    def basic(self):
        return self.observe(
            "basic",
            lambda: engine.read_vehicle(
                self.port,
                38400,
                confirmed=True,
                vehicle_confirmed=True,
                basic_confirmed=True,
            ),
        )

    def monitor(self):
        with (
            patch.object(series, "monotonic", lambda: self.dev.now),
            patch.object(series, "sleep", self.pause),
        ):
            return self.observe(
                "monitor",
                lambda: engine.read_monitor(
                    self.port,
                    38400,
                    confirmed=True,
                    vehicle_confirmed=True,
                    monitor_confirmed=True,
                    duration=1,
                    parameters=(12,),
                ),
            )

    def pause(self, t):
        self.assertEqual(t, 0.25)
        self.dev.now += t

    def test_G61_01_no_consent(self):
        for fn in (usb.check_adapter, usb.inspect_adapter):
            for flag in (1, False):
                with self.assertRaises(usb.UsbError):
                    fn(self.port, 38400, confirmed=flag)
        with self.assertRaises(usb.UsbError):
            usb.inspect_adapter("COM12", 38400, confirmed=True)
        self.assertFalse(self.dev.opened)
        self.assertFalse(store.history("model"))
        self.assertFalse(self.log.exists())

    def test_G61_02_single_echo(self):
        result = self.observe(
            "probe", lambda: usb.check_adapter(self.port, 38400, confirmed=True)
        )
        self.assertIn("Адаптер сообщил ELM327 v1.5", result)
        self.assertEqual(self.dev.bytes, [b"ATI\r"])
        self.assertEqual(self.dev.closed, 1)
        self.assertFalse(self.log.exists())
        self.assertEqual(store.get(store.history("model")[0]), self.c)

    def test_G61_03_optional(self):
        for v, p, status in (
            (b"12.4V", b"A0", "ok"),
            (b"?", b"A6", "unsupported"),
            (b"bad", b"?", "format"),
        ):
            with self.subTest(v=v):
                self.dev.responses.update(ATRV=v, ATDPN=p)
                self.dev.bytes.clear()
                self.info()
                self.assertEqual(self.dev.bytes, INFO)
                self.assertTrue(self.c.saved)
                self.assertFalse(self.c.protocol)
                self.assertEqual(self.c.event("ATRV").status, status)
                self.assertEqual(
                    self.c.event("ATDPN").status, "unsupported" if p == b"?" else "ok"
                )
                self.assertFalse(self.dev.is_open)
                if p == b"A0":
                    self.assertIn(
                        "автоматический поиск", " ".join(report.evidence(self.c))
                    )
        self.dev.responses["ATDPN"] = b"A6"
        self.scan()
        self.assertEqual(self.c.protocol, "6")

    def test_G61_04_identical_ati(self):
        self.scan()
        ok = self.c
        self.assertEqual(self.dev.bytes, [q.encode() + b"\r" for q in previous.SINGLE])
        self.dev.bytes.clear()
        self.dev.responses["ATCAF1"] = b"?"
        with self.assertRaises(usb.UsbError):
            self.scan()
        self.assertEqual(self.c.event("ATI").value, ok.event("ATI").value)
        self.assertEqual(self.c.issue, "unsupported")
        self.assertIn("настройке", report.owner(self.c))
        self.assertEqual(
            self.dev.bytes, [q.encode() + b"\r" for q in previous.SETUP[:-1]]
        )
        self.assertIn("ATPC · не отправлялась", "\n".join(report.events(self.c)))
        self.assertTrue(self.c.saved)
        self.assertFalse(self.c.protocol)

    def test_G61_05_protocol_table(self):
        for protocol, (page, rpm) in SAMPLES.items():
            with self.subTest(protocol=protocol):
                self.dev.responses.update(
                    {"0100": page, "ATDPN": ("A" + protocol).encode()}
                )
                self.dev.bytes.clear()
                result = self.scan()
                self.assertTrue(self.c.saved)
                self.assertEqual(self.c.protocol, protocol)
                addr = result.pages[0].address
                self.assertEqual(self.c.addresses, (addr,))
                self.assertEqual(result.pages[0].pids, (5, 12, 13))
                self.assertEqual(
                    series.decode(12, protocol, [rpm.decode()], {addr}), {addr: 1500}
                )
                self.assertNotIn(b"010C\r", self.dev.bytes)
                self.assertFalse(self.c.isotp)

    def test_G61_06_bad_frames(self):
        for data, p in (
            (KWP[:-1] + b"9", b"A5"),
            (KWP, b"A6"),
            (MAP11 + b"\r" + MAP11, b"A6"),
            (MAP11[:-3], b"A6"),
            (MAP11.replace(b" 06 ", b" 05 "), b"A6"),
        ):
            with self.subTest(data=data):
                self.dev.responses.update({"0100": data, "ATDPN": p})
                with self.assertRaises(usb.UsbError):
                    self.scan()
                self.assertFalse(self.c.protocol)
                if data.endswith(b"E9"):
                    self.assertEqual(self.c.issue, "checksum")
        self.dev.responses.update({"0100": b"41 00 08 18 00 00", "ATDPN": b"A6"})
        self.assertIn("не подтверждена", self.scan().summary())
        self.assertFalse(self.c.protocol)
        with self.assertRaises(usb.UsbError):
            parse_pages(0, ["41 00 08 18 00 00", MAP11.decode()])

    def test_G61_06_isotp(self):
        test_basic.responses(self.dev)
        self.dev.responses["03"] = b"7E8 10 08 43 03 03 01 04 20"
        with self.assertRaises(usb.UsbError):
            self.basic()
        self.assertFalse(self.c.isotp)
        self.dev.responses["03"] += b"\r7E8 21 01 01\r7E9 02 43 00"
        self.basic()
        self.assertTrue(self.c.isotp)
        self.assertTrue(self.c.saved)

    def test_G61_07_partial(self):
        test_basic.responses(self.dev)
        self.dev.responses["07"] = b"7E8 02 47 00"
        self.basic()
        self.assertEqual(self.c.event("07").blocks, {"7E8": "empty", "7E9": "missing"})
        self.assertEqual(self.c.outcome, "partial")
        text = diagnostic_log.render([store.entry(self.c)]).text
        self.assertIn("7E9 Нет ответа блока", text)
        self.assertIn("7E8 Кодов нет", text)
        self.assertIn("P0301", text)
        self.assertIn("СИНТЕТИЧЕСКИЕ", text)

    def test_G61_08_stop(self):
        for issue in ("timeout", "prompt", "write", "transport", "format"):
            with self.subTest(issue=issue):
                self.dev.bytes.clear()
                self.dev.issue = issue
                self.dev.responses["ATRV"] = {
                    "timeout": None,
                    "format": b"?\r12.4V",
                    "transport": OSError("SECRET-ID"),
                }.get(issue, b"12.4V")
                with self.assertRaises(usb.UsbError):
                    self.info()
                self.assertFalse(self.dev.is_open)
                self.assertEqual(self.c.issue, issue)
                self.assertEqual(self.dev.bytes, INFO[:2])
        self.dev.bytes.clear()
        self.dev.responses["ATI"] = b"ELM327 v1.5\rSECRET-ID"
        with self.assertRaises(usb.UsbError):
            self.info()
        self.assertEqual(self.dev.bytes, INFO[:1])
        self.dev.bytes.clear()
        self.dev.responses["ATI"] = b"ELM327 v1.5"
        cancel = Event()
        self.dev.on_read = cancel.set
        with self.assertRaises(usb.UsbError):
            self.info(cancel)
        self.assertEqual(self.dev.bytes, INFO[:1])
        self.assertEqual(self.c.issue, "cancelled")

    def test_G61_08_exclusive(self):
        for ctx, issue in (
            (usb._owner, "lock"),
            (patch.object(self.dev, "open", side_effect=PermissionError), "busy"),
            (patch.object(self.driver, "ports", return_value=[]), "changed"),
            (patch.object(self.driver, "ports", side_effect=OSError), "driver"),
        ):
            with ctx, self.assertRaises(usb.UsbError):
                self.info()
            self.assertEqual(self.c.issue, issue)
            self.assertFalse(self.dev.bytes)
        self.dev.responses["ATRV"] = b"12.4V"
        with (
            patch.object(self.dev, "close", side_effect=OSError),
            self.assertRaises(usb.CloseError),
        ):
            self.info()
        self.assertEqual(self.c.issue, "close")
        self.assertEqual(self.dev.bytes, INFO)
        self.dev.close()

    def test_G61_09_independent_clocks(self):
        self.dev.responses["010C"] = RPM11
        session = self.monitor()
        self.assertEqual([x["t"] for x in session.trace], [0.05, 0.35, 0.65, 0.95])
        self.assertEqual(
            self.dev.sent, [*previous.SINGLE[:-1], *(["010C"] * 4), "ATPC"]
        )
        self.assertTrue(self.c.saved)
        m = meter.metrics(self.c)
        self.assertEqual(
            (m["complete"], m["median"], m["pauses"], m["pause"], m["duration"]),
            (4, 50, 3, 750, 0.95),
        )
        self.assertAlmostEqual(m["points"]["010C", "7E8"][2], 3.3333, places=4)
        self.assertEqual(store.linked(self.c.sid, self.c.started), self.c)
        self.assertIn("3,33 Гц", diagnostic_log.render([store.entry(self.c)]).text)
        for e in self.c.events:
            e.start = 0
        self.assertIsNone(meter.metrics(self.c)["points"]["010C", "7E8"][2])

    def test_G61_09_buffer_and_addresses(self):
        self.dev.buffered = True
        self.dev.responses["0100"] = MAP11 + b"\r" + MAP11.replace(b"7E8", b"7E9")
        self.dev.responses["010C"] = RPM11 + b"\r" + RPM11.replace(b"7E8", b"7E9")

        def changed():
            if self.dev.sent[-1] == "010C":
                self.dev.responses["010C"] = RPM11

        self.dev.on_read = changed
        self.monitor()
        m = meter.metrics(self.c)
        self.assertEqual(
            (m["complete"], m["median"], m["pauses"], m["pause"]), (3, 100, 2, 500)
        )
        self.assertEqual(m["points"]["010C", "7E9"], (1, 2, None))
        self.assertAlmostEqual(m["points"]["010C", "7E8"][2], 2.85714, places=4)
        self.assertIn("Недостаточно данных", "\n".join(report.speed(self.c)))

    def test_G61_09_timeout_no_fake_rate(self):
        self.dev.responses["010C"] = None
        with self.assertRaises(usb.UsbError):
            self.monitor()
        m = meter.metrics(self.c)
        self.assertEqual((m["timeouts"], m["complete"], m["median"]), (1, 0, None))
        self.assertEqual(m["points"]["010C", "7E8"], (0, 1, None))

    def test_G61_08_wrong_echo_and_late_device(self):
        self.dev.responses["ATRV"] = b"ATDPN"
        with self.assertRaises(usb.UsbError):
            self.info()
        self.assertEqual(self.dev.bytes, INFO[:2])
        self.assertEqual(self.c.issue, "format")
        self.driver.ports.return_value[0].serial_number = "OTHER"
        with self.assertRaises(usb.UsbError):
            self.info()
        self.assertEqual(self.c.issue, "changed")
        self.assertEqual(self.dev.bytes, INFO[:2])

    def test_G61_09_driver_config(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import Mock
        import runpy
        from garage.library import ROOT

        serial = SimpleNamespace(__version__="3.5", Serial=Mock())
        with patch.dict(
            sys.modules,
            {"serial": serial, "serial.tools": SimpleNamespace(list_ports=None)},
        ):
            driver = runpy.run_path(str(ROOT / "garage_usb.py"))
            driver["device"](38400)
        options = serial.Serial.call_args.kwargs
        self.assertEqual(
            (
                options["port"],
                options["timeout"],
                options["bytesize"],
                options["parity"],
                options["stopbits"],
            ),
            (None, 0.1, 8, "N", 1),
        )
        self.dev.buffered = True
        self.dev.responses["010C"] = RPM11
        self.monitor()
        self.assertEqual(meter.metrics(self.c)["median"], 100)
        self.assertEqual(meter.metrics(self.c)["pause"], 500)
        self.assertEqual(self.dev.sent.count("010C"), 3)

    def test_G61_10_restore_60(self):
        from qa import previous_data
        from garage import history, log_schema

        version = "c8b1605fefab8b13d5c94465506bb0c67f2068b4"
        script = previous_data.SCRIPT.replace('=="2.9"', '=="6.0"')
        with (
            patch.object(previous_data, "BASE", version),
            patch.object(previous_data, "SCRIPT", script),
        ):
            previous_data.prepare(self.dir)
        before = self.log.read_bytes()
        original = history.catalog()[1][0]
        self.assertIn("P0301", original.codes)
        self.assertFalse(store.history("model"))
        self.assertEqual(self.log.read_bytes(), before)
        self.scan()
        restored = self.dir / "restored.sqlite3"
        log_schema.recover(self.log, restored)
        with patch.object(engine_log, "DATABASE", restored):
            self.assertEqual(store.linked(self.c.sid, self.c.started), self.c)
            self.assertEqual(
                engine_log.exact_session(original.session_id)["version"], "6.0"
            )
            self.assertIsNone(store.linked(original.session_id, original.started))
            self.assertIn("P0301", history.catalog()[1][-1].codes)

    def test_G61_10_history(self):
        self.run_scan(None)
        row = self.sessions()[-1]
        self.assertIsNone(store.linked(row["id"], row["started"]))
        self.info()
        first = self.c
        self.driver.ports.return_value[0].device = "COM99"
        self.port = usb.available_ports()[0]
        self.info()
        self.scan()
        self.assertEqual(len(store.history("model")), 3)
        self.assertFalse(store.history("usb"))
        self.assertEqual(store.get(store.ref(first)), first)
        store.remove(store.ref(self.c))
        self.assertIsNone(store.linked(self.c.sid, self.c.started))
        self.assertEqual(
            engine_log.exact_session(self.c.sid)["started"], self.c.started
        )
        self.assertEqual(len(self.sessions()), 2)
        self.assertEqual(len(store.history("model")), 2)
        for phrase in (b"SECRET-ID", b"COM12", b"COM99"):
            self.assertNotIn(
                phrase, self.log.with_suffix(".adapters.sqlite3").read_bytes()
            )

    def test_G61_11_compare(self):
        self.dev.responses["010C"] = RPM11
        self.monitor()
        a = self.c
        self.monitor()
        b = self.c
        self.assertNotEqual(a.sid, b.sid)
        known = ("warm", "idle")
        self.assertEqual(meter.compare(a, b, 1, 1, known, known), "")
        self.assertIn(
            "режим", meter.compare(a, b, 1, 1, ("cold", "idle"), ("warm", "idle"))
        )
        for field, value, reason in (
            ("mode", "info", "мониторинга"),
            ("protocol", "8", "Протоколы"),
            ("interval", 300, "интервалы"),
            ("baud", 9600, "скорости"),
            ("requested", (5,), "наборы"),
            ("source", "usb", "источники"),
        ):
            self.assertIn(reason, meter.compare(a, replace(b, **{field: value}), 1, 1))
        self.assertIn("машине", meter.compare(a, b, 1, None))
        self.assertIn("машине", meter.compare(a, b, 1, 2))
        b.event("0100").blocks = {"7E9": "ok"}
        self.assertIn("адреса", meter.compare(a, b, 1, 1))

    def conditions_pair(self):
        self.dev.responses["010C"] = RPM11
        self.monitor()
        a = self.c
        self.monitor()
        b = self.c
        self.assertNotEqual(a.sid, b.sid)
        return a, b

    def test_G611_01_unknown(self):
        a, b = self.conditions_pair()
        for value in (
            None,
            "",
            ("", ""),
            ("", "idle"),
            ("unknown", "unknown"),
            (None, None),
        ):
            self.assertEqual(
                meter.compare(a, b, 1, 1, value, value), meter.NEED_CONDITIONS
            )

    def test_G611_02_one_unknown(self):
        a, b = self.conditions_pair()
        known = ("cold", "idle")
        for pair in ((known, None), (("", ""), known)):
            self.assertEqual(meter.compare(a, b, 1, 1, *pair), meter.NEED_CONDITIONS)

    def test_G611_03_incomplete(self):
        a, b = self.conditions_pair()
        for value in (
            ("warm", ""),
            ("", "moving"),
            ("warm", None),
            ("warm", "unknown"),
        ):
            self.assertEqual(
                meter.compare(a, b, 1, 1, value, value), meter.NEED_CONDITIONS
            )

    def test_G611_04_mode(self):
        self.assertEqual(
            meter.compare(
                *self.conditions_pair(), 1, 1, ("cold", "idle"), ("cold", "moving")
            ),
            meter.DIFFERENT_CONDITIONS,
        )

    def test_G611_05_phase(self):
        self.assertEqual(
            meter.compare(
                *self.conditions_pair(), 1, 1, ("warm", "idle"), ("cold", "idle")
            ),
            meter.DIFFERENT_CONDITIONS,
        )

    def test_G611_06_known(self):
        a, b = self.conditions_pair()
        self.assertFalse(meter.compare(a, b, 1, 1, ("cold", "idle"), ("cold", "idle")))
        self.assertTrue(meter.compare(a, a, 1, 1, ("cold", "idle"), ("cold", "idle")))

    def test_G611_10_legacy(self):
        from garage import history, review_store

        a, b = self.conditions_pair()
        for c in (a, b):
            r = history.check_from_row(engine_log.exact_session(c.sid))
            self.assertEqual(review_store.load(r).phase, "")
            self.assertEqual(store.conditions(c), ("", ""))
        self.assertEqual(
            meter.compare(a, b, 1, 1, store.conditions(a), store.conditions(b)),
            meter.NEED_CONDITIONS,
        )

    def test_G61_12_allowlist(self):
        self.dev.responses["ATRV"] = b"C:\\Users\\SECRET-ID COM12 XTA11111111111111"
        self.info()
        data = diagnostic_log.render([store.entry(self.c)]).text
        self.assertIn("Ошибка формата", data)
        self.assertNotRegex(data, r"SECRET|COM12|Users|XTA111|0902|49 02")
        entry = store.entry(self.c)
        self.c.event("ATI").value = "ELM327 v1.5 SECRET-ID"
        with self.assertRaises(ValueError):
            diagnostic_log.render([entry])
