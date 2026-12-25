import json
import unittest
from pathlib import Path

from garage.decoder import decode
from garage.display import render
from garage.source import load_recording

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PROFILES = ("logan", "kalina")
QUERIES = ("010C", "0105", "010D", "03", "07", "0A")
NORMAL = (1500, 76, 45, (), (), ())


class ExamplesTest(unittest.TestCase):
    def test_all_exports_at_300(self):
        # Отличия от обычного ответа для каждой из семи записей.
        changes = {
            "ok": {},
            "pending": {"07": ("ok", ("P0301",))},
            "stored": {"03": ("ok", ("P0301",))},
            "nodata": {"03": ("nodata", None)},
            "broken": {"010C": ("broken", None), "03": ("broken", None)},
            "timeout": {q: ("timeout", None) for q in QUERIES},
            "unsupported": {"0105": ("unsupported", None)},
        }
        for profile in PROFILES:
            for scenario, overrides in changes.items():
                with self.subTest(profile=profile, scenario=scenario):
                    path = EXAMPLES / f"{profile}-{scenario}.json"
                    rec = load_recording(path)
                    self.assertEqual(rec.history_key, ("simulator", profile))
                    self.assertTrue(rec.is_training)
                    self.assertEqual(rec.scenario, scenario)
                    self.assertEqual(rec.ecu, "test-engine")
                    self.assertEqual(rec.selected_s, 300)
                    self.assertEqual(rec.at(), rec.at(300))
                    expected = {q: ("ok", v) for q, v in zip(QUERIES, NORMAL)}
                    expected.update(overrides)
                    actual = {r.q: (r.status, r.value) for r in rec.at(300).readings}
                    self.assertEqual(actual, expected)

    def test_every_reading_matches_export(self):
        count = 0
        for path in sorted(EXAMPLES.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            rec = load_recording(path)
            self.assertEqual(len(rec.frames), 61)
            for original in data["frames"]:
                frame = rec.at(original["seconds"])
                self.assertEqual(frame.seconds, original["seconds"])
                for row, item in zip(frame.readings, original["readings"], strict=True):
                    value = (
                        list(row.value) if isinstance(row.value, tuple) else row.value
                    )
                    self.assertEqual(
                        (row.q, row.raw, row.status, value),
                        (item["q"], item["raw"], item["status"], item["value"]),
                        f"{path.name}, {frame.seconds} с, {row.q}",
                    )
                    count += 1
        self.assertEqual(count, 14 * 61 * 6)

    def test_timeout_does_not_reuse_values(self):
        for profile in PROFILES:
            with self.subTest(profile=profile):
                rec = load_recording(EXAMPLES / f"{profile}-timeout.json")
                self.assertEqual(
                    tuple(r.value for r in rec.at(290).readings),
                    (1578, 75, 47, (), (), ()),
                )
                for t in (300, 310, 600):
                    for row in rec.at(t).readings:
                        self.assertEqual(
                            (row.status, row.raw, row.value), ("timeout", None, None)
                        )
                    text = render(rec, t)
                    self.assertEqual(text.count("timeout "), 6)
                    self.assertNotIn("Кодов нет", text)
                    self.assertNotIn("об/мин", text)

    def test_display_distinguishes_missing_readings(self):
        for scene, message, empty_lists in (
            ("ok", "1500 об/мин", 3),
            ("pending", "P0301", 2),
            ("nodata", "Нет данных", 2),
            ("broken", "Ошибка формата", 2),
            ("unsupported", "Не поддерживается", 3),
        ):
            with self.subTest(scene=scene):
                text = render(load_recording(EXAMPLES / f"kalina-{scene}.json"))
                for label in (
                    "Replay",
                    "Учебные данные",
                    "simulator",
                    "Lada Kalina",
                    "test-engine",
                    "300 с (05:00)",
                    message,
                ):
                    self.assertIn(label, text)
                self.assertEqual(text.count("Кодов нет"), empty_lists)

    def test_same_measurements_separate_histories(self):
        logan, kalina = [load_recording(EXAMPLES / f"{p}-ok.json") for p in PROFILES]
        self.assertEqual(logan.frames, kalina.frames)
        self.assertNotEqual(logan.history_key, kalina.history_key)
        self.assertEqual(logan.at(0).readings[2].value, 0)
        self.assertEqual(logan.at(600).readings[0].value, 780)


class DecoderTest(unittest.TestCase):
    def test_raw_arithmetic(self):
        self.assertEqual(decode("010C", "41 0C 17 71").value, 1500.25)
        self.assertEqual(decode("0105", "41 05 00").value, -40)
        self.assertEqual(decode("010D", "41 0D 00").value, 0)

    def test_code_families_and_empty_list(self):
        codes = decode("0A", "4A 04 03 01 5A BC AB CD FF FF")
        self.assertEqual(codes.value, ("P0301", "C1ABC", "B2BCD", "U3FFF"))
        self.assertEqual(decode("03", "43 00").value, ())
        self.assertIsNone(decode("03", "NO DATA").value)

    def test_malformed_replies_have_no_value(self):
        for q, raw in (
            ("010C", "42 0C 17 70"),
            ("010C", "41 0D 17 70"),
            ("010C", "41 0C 17"),
            ("010D", "41 0D 00 01"),
            ("0105", "41 05 XY"),
            ("0105", "41 05  74"),
            ("010C", "410C1770"),
            ("010C", "41 0c 17 70"),
            ("03", "43 01 03"),
            ("03", "43 00 03 01"),
            ("03", "47 00"),
        ):
            with self.subTest(q=q, raw=raw):
                result = decode(q, raw)
                self.assertEqual((result.status, result.value), ("broken", None))
