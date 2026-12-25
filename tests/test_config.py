"""Проверки учебных копий и границы между настройками и поездками."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from garage.__main__ import main
from garage.config import compare
from garage.config_display import render_diff
from garage.config_source import load_config, validate_config
from garage.source import load_recording

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "config-examples"
TRIPS = ROOT / "examples"
INITIAL = CONFIGS / "logan-initial.json"
ENABLED = CONFIGS / "logan-enabled.json"


def run_cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(map(str, args)))
    return code, out.getvalue(), err.getvalue()


class ConfigExamplesTest(unittest.TestCase):
    def test_validate_four_files(self):
        for profile, car in (("logan", "Renault Logan II"), ("kalina", "Lada Kalina")):
            for version in ("initial", "enabled"):
                with self.subTest(profile=profile, version=version):
                    path = CONFIGS / f"{profile}-{version}.json"
                    config = load_config(path)
                    self.assertEqual(config.profile, profile)
                    self.assertEqual(config.source, "simulator")
                    self.assertEqual(config.format, "garage.config.v1")
                    code, out, err = run_cli("config", "validate", path)
                    self.assertEqual((code, err), (0, ""))
                    self.assertIn(car, out)
                    self.assertIn("Источник — Симулятор", out)
                    self.assertIn("Конфигурация корректна.", out)

    def test_five_changes_for_each_profile(self):
        for profile, light, delay in (("logan", 80, 20), ("kalina", 60, 10)):
            with self.subTest(profile=profile):
                first = load_config(CONFIGS / f"{profile}-initial.json")
                second = load_config(CONFIGS / f"{profile}-enabled.json")
                result = compare(first, second)
                self.assertEqual(result.profile, profile)
                self.assertEqual(result.source, "simulator")
                self.assertEqual(
                    [(c.parameter.key, c.before, c.after) for c in result.changes],
                    [
                        ("light", light, 100),
                        ("delay", delay, 45),
                        ("trip", False, True),
                        ("temp", False, True),
                        ("clock", False, True),
                    ],
                )

    def test_diff_cli_and_files_unchanged(self):
        files = list(CONFIGS.glob("*.json"))
        before = {path: path.read_bytes() for path in files}
        for profile in ("logan", "kalina"):
            first = CONFIGS / f"{profile}-initial.json"
            second = CONFIGS / f"{profile}-enabled.json"
            for path in (first, second):
                self.assertEqual(run_cli("config", "validate", path)[0], 0)
            code, out, err = run_cli("config", "diff", first, second)
            self.assertEqual((code, err), (0, ""))
            self.assertIn("Обнаружено изменений — 5", out)
            self.assertIn("100 %", out)
            self.assertIn("45 с", out)
            self.assertEqual(out.count("Выкл → Вкл"), 3)
            self.assertTrue(out.endswith("Изменения не применены.\n"))
        self.assertEqual(before, {path: path.read_bytes() for path in files})

    def test_equal_configs(self):
        config = load_config(INITIAL)
        self.assertEqual(compare(config, config).changes, ())
        code, out, err = run_cli("config", "diff", INITIAL, INITIAL)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Изменений нет.", out)
        self.assertNotIn("→", out)

    def test_reverse_direction(self):
        a, b = load_config(INITIAL), load_config(ENABLED)
        reverse = compare(b, a)
        self.assertEqual(
            [(c.parameter, c.after, c.before) for c in reverse.changes],
            [(c.parameter, c.before, c.after) for c in compare(a, b).changes],
        )
        self.assertIn("100 % → 80 %", render_diff(reverse))
        self.assertIn("Вкл → Выкл", render_diff(reverse))

    def test_only_changed_parameter_shown(self):
        doc = json.loads(INITIAL.read_bytes())
        doc["settings"]["delay"] = 0
        result = compare(load_config(INITIAL), validate_config(doc))
        text = render_diff(result)
        self.assertIn("Освещение салона", text)
        self.assertIn("20 с → 0 с", text)
        self.assertEqual(text.count("→"), 1)
        self.assertNotIn("Подсветка приборов", text)
        self.assertNotIn("Выкл", text)

    def test_reject_other_profile_even_for_equal_settings(self):
        other = CONFIGS / "kalina-enabled.json"
        code, out, err = run_cli("config", "diff", ENABLED, other)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("разных автомобилей", err)

    def test_reject_trips_as_configs_and_configs_as_trips(self):
        for path in TRIPS.glob("*.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                load_config(path)
        for path in CONFIGS.glob("*.json"):
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(ValueError, "конфигурация"),
            ):
                load_recording(path)
        self.assertEqual(
            run_cli("config", "validate", TRIPS / "logan-ok.json")[:2], (1, "")
        )
        self.assertEqual(run_cli("replay", INITIAL)[:2], (1, ""))


class ConfigValidationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "copy.json"
        self.doc = json.loads(INITIAL.read_bytes())

    def test_unknown_format_source_or_profile(self):
        for key, value in (
            ("format", "garage.config.v2"),
            ("format", 1),
            ("source", "usb"),
            ("source", None),
            ("profile", "other"),
            ("profile", ["logan"]),
        ):
            with (
                self.subTest(key=key, value=value),
                self.assertRaisesRegex(ValueError, key),
            ):
                validate_config({**self.doc, key: value})

    def test_exact_fields_at_both_levels(self):
        for section in (self.doc, self.doc["settings"]):
            for key in list(section):
                with self.subTest(key=key):
                    value = section.pop(key)
                    with self.assertRaisesRegex(ValueError, "отсутствует поле"):
                        validate_config(self.doc)
                    section[key] = value
            section["extra"] = True
            with self.assertRaisesRegex(ValueError, "неизвестное поле"):
                validate_config(self.doc)
            del section["extra"]
        for invalid in (None, [], "settings", 1):
            with (
                self.subTest(invalid=invalid),
                self.assertRaisesRegex(ValueError, "объект"),
            ):
                validate_config({**self.doc, "settings": invalid})

    def test_strict_types_and_disallowed_values(self):
        invalid = {
            "light": (True, 80.0, "80", 0, 90, 101, None),
            "delay": (False, 0.0, "20", -1, 15, 60, []),
            "trip": (1, 0, "true", None),
            "temp": (0.0, "false", {}, []),
            "clock": (0, 1, "yes", None),
        }
        for key, bad_values in invalid.items():
            settings = self.doc["settings"]
            for value in bad_values:
                with (
                    self.subTest(key=key, value=value),
                    self.assertRaisesRegex(ValueError, key),
                ):
                    validate_config({**self.doc, "settings": {**settings, key: value}})

    def test_all_permitted_numbers(self):
        for light in (40, 60, 80, 100):
            for delay in (0, 10, 20, 30, 45):
                with self.subTest(light=light, delay=delay):
                    self.doc["settings"].update(light=light, delay=delay)
                    settings = validate_config(self.doc).settings
                    self.assertEqual((settings.light, settings.delay), (light, delay))

    def test_duplicate_keys_at_both_levels(self):
        text = json.dumps(self.doc)
        for key, duplicate in (("source", '"simulator"'), ("delay", "20")):
            self.path.write_text(
                text.replace(f'"{key}":', f'"{key}": {duplicate}, "{key}":'),
                encoding="utf-8",
            )
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(ValueError, "повтор поля"),
            ):
                load_config(self.path)

    def test_bad_json(self):
        for raw in (b"{", b'{"a":NaN}', b"[]", b"\xff", b""):
            self.path.write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                load_config(self.path)

    def test_size_boundary_in_bytes(self):
        exact = INITIAL.read_bytes().ljust(16384, b" ")
        self.path.write_bytes(exact)
        self.assertEqual(load_config(self.path), load_config(INITIAL))
        self.path.write_bytes(exact + b" ")
        with self.assertRaisesRegex(ValueError, "16384"):
            load_config(self.path)

    def test_no_partial_output_if_either_file_is_bad(self):
        del self.doc["settings"]["clock"]
        data = json.dumps(self.doc).encode()
        self.path.write_bytes(data)
        for pair in ((INITIAL, self.path), (self.path, ENABLED)):
            with self.subTest(pair=pair):
                code, out, err = run_cli("config", "diff", *pair)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("copy.json", err)
                self.assertIn("clock", err)
                self.assertEqual(self.path.read_bytes(), data)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_small_trip_and_mixed_document(self):
        with self.assertRaisesRegex(ValueError, "запись поездки"):
            validate_config({"schema_version": 1, "frames": []})
        trip = json.loads((TRIPS / "logan-ok.json").read_bytes())
        self.path.write_text(json.dumps({**trip, **self.doc}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "конфигурация"):
            load_recording(self.path)

    def test_both_failures_reported_without_diff(self):
        second = self.path.with_name("second.json")
        self.path.write_bytes(b"{")
        self.doc["settings"]["light"] = 99
        second.write_text(json.dumps(self.doc), encoding="utf-8")
        code, out, err = run_cli("config", "diff", self.path, second)
        self.assertEqual((code, out), (1, ""))
        for expected in ("copy.json", "повреждён JSON", "second.json", "light"):
            self.assertIn(expected, err)
