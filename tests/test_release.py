"""Этапы 05–13. Только временные данные и модели обмена."""

from contextlib import redirect_stdout
from dataclasses import replace
from datetime import date
from io import StringIO
import itertools
import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from garage import (
    __version__,
    brief,
    engine,
    engine_log,
    history,
    identity,
    series,
    service,
    transports,
    virtual_config as cfg,
)
from garage.usb import UsbError
from garage.__main__ import main

if __package__:
    from .test_inspection import Base
else:
    from test_inspection import Base


class Offline(Base):
    def test_version(self):
        output = StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as result:
            main(["--version"])
        self.assertEqual(result.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), f"Garage {__version__}")

    def test_intervals(self):
        tl = series.Timeline()
        rows = [[1500, 76, 0, 14.2, 3.1, 1.6, 28, 34] for _ in range(601)]
        for t, size in [(300, 61), (0, 31), (600, 31)]:
            tl.seek(t)
            interval = tl.mark("Стук")
            doc = series.series_doc(rows, interval)
            self.assertEqual(len(doc["points"]), size)
            self.assertEqual(doc["start"], max(0, t - 30))
            for fmt in ("csv", "json"):
                path = self.dir / f"{t}.{fmt}"
                series.save(path, doc)
                if fmt == "csv":
                    self.assertEqual(
                        len(path.read_text(encoding="utf-8-sig").splitlines()), size + 1
                    )
                else:
                    self.assertEqual(json.loads(path.read_text(encoding="utf-8")), doc)
        doc["points"][0][-1] = True
        with self.assertRaises(UsbError):
            series.validate(doc)
        tl.flow()
        for _ in range(300):
            tl.advance()
        event = tl.mark()
        self.assertEqual(event.end, 300)
        self.assertTrue(event.pending)
        for _ in range(13):
            tl.advance()
        tl.finish()
        self.assertFalse(event.pending)
        self.assertEqual(event.end, 313)
        self.assertEqual(series.stats([1, None, 3]), (1, 2, 3, 1))

    def test_eight_parameters(self):
        for pid, data, value in [
            (12, "17 70", 1500),
            (5, "74", 76),
            (13, "00", 0),
            (66, "37 78", 14.2),
            (6, "84", 3.125),
            (7, "82", 1.5625),
            (4, "FF", 100),
            (15, "4A", 34),
        ]:
            size = 2 + len(data.split())
            line = f"7E8 {size:02X} 41 {pid:02X} {data}"
            self.assertEqual(
                series.decode(pid, "6", [line], {"7E8", "7E9"}),
                {"7E8": value, "7E9": None},
            )
            with self.assertRaises(UsbError):
                series.decode(pid, "6", [line], {"7E9"})
        self.assertEqual(series._WIRE[4], b"0104\r")
        self.assertNotIn(b"04\r", series._WIRE.values())

    def monitor(self, **kwargs):
        self.dev.responses["0100"] = b"7E8 06 41 00 08 10 00 00"
        return engine.read_monitor(
            "COM12",
            38400,
            confirmed=True,
            vehicle_confirmed=True,
            monitor_confirmed=True,
            duration=3,
            **kwargs,
        )

    def test_clock_readback(self):
        with self.assertRaises(UsbError):
            engine.read_monitor("COM12", 38400, confirmed=True, vehicle_confirmed=True)
        self.load.assert_not_called()
        cap = series.Capture()
        self.assertFalse(cap.mark())

        def sleeping(seconds):
            self.assertGreaterEqual(seconds, 0.25)
            if not cap.marks:
                self.assertTrue(cap.mark())

        with (
            patch("garage.series.monotonic", side_effect=itertools.count(0, 0.15)),
            patch("garage.series.sleep", side_effect=sleeping),
        ):
            s = self.monitor(capture=cap)
        self.assertFalse(cap.mark())
        self.assertEqual(len(s.marks), 1)
        self.assertEqual(self.dev.sent[-1], "ATPC")
        self.assertNotIn("010D", self.dev.sent)
        self.assertEqual({p["pid"] for p in s.trace}, {5, 12})
        self.assertTrue(
            series.rate(series.measured(s.trace, s.protocol, "7E8", 12)) > 0
        )
        data = json.loads(engine_log.exact_session(s.session_id)["details"])
        self.assertEqual(data["marks"], s.marks)
        self.assertEqual(data["trace"], s.trace)
        doc = series.trace_document(s.protocol, s.trace, s.marks)
        self.assertEqual(series.cut(doc, s.marks[0]), doc)
        for ext in ("json", "csv"):
            series.save_trace(self.dir / ("points." + ext), doc)
        for key, bad in [
            ("t", -1),
            ("values", {"7E8": 777}),
            ("raw", ["7E8 03 41 04 AA"]),
            ("pid", True),
        ]:
            changed = json.loads(json.dumps(doc))
            changed["points"][0][key] = bad
            with self.assertRaises(UsbError):
                series.check_trace(changed)

    def test_stopped_monitor_retains_points(self):
        cancel = Event()

        def stop(delay):
            cancel.set()
            return True

        with (
            patch.object(cancel, "wait", side_effect=stop),
            self.assertRaises(UsbError),
        ):
            self.monitor(cancel=cancel)
        self.assertEqual(self.dev.closed, 1)
        row = self.sessions()[0]
        self.assertEqual(row["status"], "cancelled")
        self.assertEqual(len(json.loads(row["details"])["trace"]), 1)

    def test_transport_contract(self):
        replies = {q: b"OK" for q in engine._WIRE}
        replies.update(self.dev.responses)
        for method in ("usb", "spp", "ble"):
            with self.subTest(method=method):
                cancel = Event()
                channel = transports.ModelChannel(method, replies, cancel)
                ticket = channel.open()
                session = engine.Session(basic=True)
                engine._read(channel, session, cancel)
                self.assertIn("P0301", session.summary())
                self.assertEqual(channel.sent[-1], "ATPC")
                for wire in (b"04\r", b"010C\r04\r", b"2701\r"):
                    with self.assertRaises(UsbError):
                        channel.write(wire)
                channel.close()
                with self.assertRaises(UsbError):
                    channel.read(1)
                channel.open()
                self.assertFalse(channel.notify(ticket, b"OLD\r>"))
                cancel.set()
                with self.assertRaises(UsbError):
                    channel.write(b"ATI\r")
                cancel.clear()
                channel.responses["ATI"] = None
                channel.write(b"ATI\r")
                self.assertTrue(channel.notify(channel.epoch, b"ELM"))
                self.assertTrue(channel.notify(channel.epoch, b"327\r>"))
                self.assertEqual(channel.read(30), b"ELM327\r>")
                channel.close()
                replies["ATI"] = b"ELM327 v1.5"

    def test_timeout_and_reopen(self):
        from garage.usb import _identify, _connection

        for method in ("usb", "spp", "ble"):
            channel = transports.ModelChannel(method, {"ATI": None})
            channel.open()
            with self.assertRaises(UsbError) as err:
                _identify(channel, None)
            self.assertEqual(err.exception.status, "timeout")
            channel.close()
            channel.responses["ATI"] = b"ELM327 v1.5"
            channel.open()
            self.assertIn("ELM327", _identify(channel, None))
            channel.close()
        with _connection("COM12", 38400, True, None):
            with self.assertRaises(UsbError):
                with _connection("COM12", 38400, True, None):
                    self.fail("Два владельца порта")
        self.assertFalse(self.dev.is_open)
        self.assertEqual(self.dev.closed, 1)

    def test_discovery_separate(self):
        valid = SimpleNamespace(
            device="COM12", vid=None, pid=None, hwid="BTHENUM\\device"
        )
        usb = SimpleNamespace(device="COM4", vid=1, pid=2, hwid="BTHENUM\\device")
        self.assertEqual(transports.spp_candidates([valid, usb]), ("COM12",))
        self.assertFalse(transports.spp_candidates([valid, valid]))
        for method in ("spp", "ble"):
            with self.assertRaises(UsbError):
                transports.discover(method)
        self.load.assert_not_called()

    def test_archive_rollback(self):
        from garage import log_schema
        from shutil import copy2

        self.scan()
        backup = self.dir / "before.sqlite3"
        copy2(self.log, backup)
        old = self.log.read_bytes()
        original = engine_log.exact_session(1)["details"]
        self.assertEqual(self.log.read_bytes(), old)
        self.assertEqual(backup.read_bytes(), old)
        vehicle = history.save_card(name="Пример", km=125)
        service.Book().save(
            vehicle, service.parse("Шины", "2026-03-16", "120", "Шины", "5.05")
        )
        history.bind(1, vehicle)
        ident = identity.lookup(b"TESTCAR0000000123")
        s = engine.read_vehicle(
            "COM12", 38400, confirmed=True, vehicle_confirmed=True, basic_confirmed=True
        )
        other = identity.attach(s.session_id, ident, "Второй пример")
        after = self.dir / "after.sqlite3"
        log_schema.recover(self.log, after)
        with patch("garage.engine_log.DATABASE", after):
            self.assertEqual(identity.lookup(b"TESTCAR0000000123").vehicle, other)
            self.assertEqual(len(service.Book().entries(vehicle)), 1)
        with patch("garage.engine_log.DATABASE", backup):
            self.assertEqual(engine_log.exact_session(1)["details"], original)
            self.assertFalse(service.Book().rows)
        self.assertEqual(backup.read_bytes(), old)
        self.assertEqual(engine_log.exact_session(1)["vehicle_id"], vehicle)

    def test_secret_changed(self):
        result = engine.read_vehicle(
            "COM12", 38400, confirmed=True, vehicle_confirmed=True, basic_confirmed=True
        )
        m = identity.lookup(b"TESTCAR0000000123")
        (self.dir / "garage-vin.key").write_bytes(b"x" * 32)
        with self.assertRaises(UsbError):
            identity.attach(result.session_id, m, "Имя")
        self.assertFalse(history.catalog()[0])

    def test_jobs(self):
        car = history.save_card(name="Первая", km=84620)
        other = history.save_card(name="Вторая", km=2000)
        book = service.Book()
        book.today = date(2026, 12, 25)
        job = service.parse(
            "Масло",
            "2026-03-16",
            "75400",
            "ТО",
            "650,09",
            "Пример",
            "10000",
            "2027-03-16",
        )
        key = book.save(car, job)
        self.assertEqual(service.Book().entries(car)[key].cents, 65009)
        self.assertFalse(book.entries(other))
        cards = history.catalog()[0]
        self.assertEqual(cards[car].km, 84620)
        self.assertIn("780 км", next(book.reminders(cards))[3])
        self.assertTrue(job.remaining(75400, date(2027, 3, 2))[1])
        self.assertFalse(job.remaining(75400, date(2026, 12, 1))[1])
        stale = service.Book()
        book.save(car, replace(job, cents=101), key)
        with self.assertRaises(UsbError):
            stale.save(car, None, key)
        with self.assertRaises(UsbError):
            book.save(other, None, key)
        new = book.save(car, replace(job, day="2026-12-25", km=85400), repeat=key)
        self.assertTrue(service.Book().entries(car)[key].closed)
        self.assertFalse(list(book.reminders(cards)))
        book.save(car, None, new)
        self.assertFalse(book.entries(car)[key].closed)
        book.save(car, None, key)
        self.assertEqual(service.Book().entries(car), {})
        self.assertEqual(history.catalog()[0][car].km, 85400)

    def test_job_validation(self):
        for d, k, c, i in [
            ("2026-02-31", "123", "1", ""),
            ("2025-01-02", "-1", "1", ""),
            ("2025-01-02", "1", "0.001", "1"),
            ("2025-01-02", "1", "1", "0"),
        ]:
            with self.assertRaises(UsbError):
                service.parse("Масло", d, k, "ТО", c, interval=i)

    def test_virtual_roundtrip(self):
        path = self.dir / "панель.sqlite3"
        state = cfg.PanelState(path, "logan")
        stale = cfg.PanelState(path, "logan")
        state.draft.update(
            light=10,
            delay=90,
            trip=True,
            temp=True,
            clock=True,
            comfort=True,
            follow=True,
        )
        state.save("Исходная копия", copy=True)
        self.assertEqual(state.copies[0][3], state.original)
        self.assertEqual(len(cfg.diff(state.current, state.draft)), 7)
        state.save("Все семь")
        with self.assertRaises(UsbError):
            state.save("Повтор")
        with self.assertRaises(UsbError):
            stale.save("Конфликт", target=state.current)
        fresh = cfg.PanelState(path, "logan")
        self.assertEqual(fresh.current, state.current)
        copy = self.dir / "Копия.json"
        fresh.export(copy)
        self.assertEqual(fresh.load(copy), fresh.current)
        other = cfg.PanelState(path, "kalina")
        with self.assertRaises(UsbError):
            other.load(copy)
        self.assertEqual(other.current, cfg.defaults("kalina"))
        fresh.save("Возврат", target=fresh.copies[0][3])
        self.assertEqual(cfg.PanelState(path, "logan").current, state.original)
        for key, value in (
            ("trip", 1),
            ("light", 11),
            ("delay", 95),
            ("unknown", True),
        ):
            with self.assertRaises(UsbError):
                cfg.parse(state.document({**state.current, key: value}), "logan")
        v1 = dict(
            format="garage.config.v1",
            source="simulator",
            profile="logan",
            settings=dict(light=40, delay=45, trip=True, temp=False, clock=True),
        )
        self.assertEqual(
            cfg.parse(v1, "logan"), dict(**v1["settings"], comfort=False, follow=False)
        )

    def test_actual_record_report(self):
        self.scan()
        r = history.catalog()[1][0]
        r = replace(r, memo="<script>текст</script> TESTCAR0000000123")
        for shop in (True, False):
            doc = brief.report(r, shop, True)
            self.assertIn("P0301", doc)
            self.assertNotIn("Учебные", doc)
            self.assertIn("&lt;script&gt;", doc)
            self.assertNotIn("TESTCAR", doc)
            self.assertNotIn("<script>", doc)
            self.assertNotIn("текст", brief.report(r, shop))
        self.assertIn("недостаточно", brief.answer(r, "что на луне"))
