"""Проверки Garage 2.9. Только данные в памяти, без библиотек Qt."""

from dataclasses import replace
import unittest

from garage import brief, history, series
from garage_qt.demo_data import fixture


def check(sid, kind="log", **fields):
    result = fixture(kind)
    record = history.Check(
        sid,
        1,
        "Logan",
        f"2026-12-{sid:02}T12:00",
        "fixture",
        "usb",
        "manual",
        result.status,
        100000,
        "",
        result.protocol,
        result,
        "demo",
    )
    return replace(record, **fields)


class Audit(unittest.TestCase):
    def test_elapsed_not_timer_count(self):
        for rate in (1, 2, 5, 10):
            with self.subTest(rate=rate):
                tl = series.Timeline(speed=rate, running=True)
                for ms in (1, 799, 25, 1175, 7500, 500):
                    tl.advance(ms)
                self.assertEqual(tl.position, 300 + 10 * rate)
                self.assertEqual(tl.remainder_ms, 0)

    def test_speed_change_seek_and_end(self):
        tl = series.Timeline(speed=10, position=120)
        tl.advance(1275)
        self.assertEqual(tl.position, 132)
        tl.speed = 1
        tl.advance(250)
        self.assertEqual(tl.position, 133)
        tl.advance(999)
        tl.seek(597)
        tl.advance(1)
        self.assertEqual(tl.position, 597)
        tl.start = 597
        tl.advance(8000)
        tl.advance(2000)
        self.assertEqual([(c.start, c.end) for c in tl.clips], [(597, 600)])
        self.assertFalse(tl.running)

    def test_flow_has_no_future_samples(self):
        tl = series.Timeline(selection=(12, 72))
        tl.flow()
        self.assertIsNone(tl.selection)
        mark = tl.mark("Толчок")
        tl.advance(4871)
        self.assertEqual((tl.position, tl.limit, mark.end), (4, 4, 4))
        self.assertTrue(mark.pending)
        tl.advance(30000)
        self.assertFalse(mark.pending)
        self.assertEqual(mark.end, 30)

    def test_comparison_index_matches_full_search(self):
        records = [
            check(1, "prior"),
            check(2, "partial"),
            check(3),
            check(4, "clean"),
            check(5, vehicle_id=None),
            check(6, vehicle_id=2),
            check(7, source="usb"),
            check(8, protocol="5"),
            check(9, started=""),
            check(10, started="2026-12-10T12:00+03:00"),
            check(11, started="2026-12-11T12:00+03:00"),
        ]
        results = records[2:][::-1]
        expected = [
            (r, b.address)
            for r in results
            for b in r.result.blocks
            if any(history.compatible(old, r, b.address) for old in records)
        ]
        self.assertTrue(expected)
        self.assertEqual(list(history.comparable(records[::-1], results)), expected)

    def test_lookup_and_incomplete_reading(self):
        r = check(1)
        self.assertIn("P0420 в полученных ответах не найден", r.result.absent("P0420"))
        self.assertIn("P0301", brief.code_details(r))
        self.assertNotIn("компрессия", r.result.absent("P0420"))
        partial = check(2, "partial")
        text = partial.result.absent("P0420")
        self.assertIn("неполная", text)
        self.assertIn("P0420", text)
        self.assertIn("P0301", partial.codes)
        self.assertNotIn("без кодов", text)
        self.assertIn("U0123", check(3, "ok").result.absent("U0123"))

    def test_log_keeps_source_codes_and_units(self):
        from garage.diagnostic_log import render, Entry

        text = render([Entry(check(1))]).text
        for key in ("УЧЕБНЫЕ", "P0133", "P0301", "7E8", "7E9", "км/ч", "об/мин"):
            self.assertIn(key, text)
        self.assertGreater(len(text), 800)
