import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from garage.__main__ import main
from garage.source import load_recording

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "logan-ok.json"


class ValidationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "kalina-stored.json"
        self.original = EXAMPLE.read_text(encoding="utf-8")
        self.doc = json.loads(self.original)

    def save_copy(self):
        self.path.write_text(json.dumps(self.doc), encoding="utf-8")

    def run_replay(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["replay", str(self.path), *args])
        return code, out.getvalue(), err.getvalue()

    def assert_rejected(self, reason, *args):
        before = self.path.read_bytes()
        code, out, err = self.run_replay(*args)
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")
        self.assertIn(reason, err)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_profile_and_time_come_from_export(self):
        self.doc["selected_s"] = 0
        self.doc["frames"][0]["readings"].reverse()
        self.save_copy()
        rec = load_recording(self.path)
        self.assertEqual(rec.path, self.path)
        self.assertEqual(rec.history_key, ("simulator", "logan"))
        self.assertEqual(rec.at().seconds, 0)
        self.assertEqual(rec.at(600).seconds, 600)
        self.assertEqual(rec.selected_s, 0)
        code, out, err = self.run_replay()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Renault Logan II", out)
        self.assertIn("0 с (00:00)", out)
        self.assertIn("1150 об/мин", out)
        self.assertIn("780 об/мин", self.run_replay("--at", "600")[1])

    def test_values_are_not_generated_from_scenario(self):
        self.doc["frames"][30]["readings"][0].update(raw="41 0C FF FF", value=16383.75)
        self.save_copy()
        self.assertIn("16383,75 об/мин", self.run_replay()[1])

    def test_invalid_times(self):
        self.save_copy()
        self.assert_rejected("--at", "--at", "100", "--at", "300")
        for value in ("-10", "301", "610", "1.5", "утро"):
            with self.subTest(value=value):
                self.assert_rejected("--at", "--at", value)

    def test_invalid_metadata_even_with_explicit_time(self):
        for key, value in (
            ("schema_version", 2),
            ("schema_version", True),
            ("source", "usb"),
            ("profile", "other"),
            ("scenario", "other"),
            ("ecu", "other"),
            ("selected_s", 301),
            ("selected_s", False),
            ("selected_s", "300"),
        ):
            with self.subTest(key=key, value=value):
                self.doc = json.loads(self.original)
                self.doc[key] = value
                self.save_copy()
                self.assert_rejected(key, "--at", "300")

    def test_missing_and_duplicate_times(self):
        frames = self.doc["frames"]
        frames[-1]["seconds"] = 590
        self.save_copy()
        self.assert_rejected("600 с")
        frames.pop()
        self.save_copy()
        self.assert_rejected("61")

    def test_wrong_request_set(self):
        rows = self.doc["frames"][0]["readings"]
        rows[0]["q"] = "04"
        self.save_copy()
        self.assert_rejected("неизвестный запрос '04'")
        rows[0] = rows[1]
        self.save_copy()
        self.assert_rejected("повтор запроса")
        rows.pop()
        self.save_copy()
        self.assert_rejected("шесть")

    def test_corruption_after_selected_time(self):
        for changes, reason in (
            ({"value": 1500}, "value"),
            ({"raw": "41 0C 0C"}, "broken"),
            ({"raw": "41 0D 0C 30"}, "broken"),
            ({"raw": "41 0C 0C ZZ"}, "broken"),
            ({"raw": None}, "raw=null"),
            ({"raw": 780}, "raw"),
            ({"status": "unsupported"}, "status"),
        ):
            with self.subTest(changes=changes):
                self.doc = json.loads(self.original)
                self.doc["frames"][-1]["readings"][0].update(changes)
                self.save_copy()
                self.assert_rejected(reason, "--at", "300")

    def test_false_is_not_zero_and_missing_is_not_null(self):
        row = self.doc["frames"][0]["readings"][2]
        row["value"] = False
        self.save_copy()
        self.assert_rejected("value")
        row.update(raw=None, status="timeout")
        del row["value"]
        self.save_copy()
        self.assert_rejected("value")

    def test_invalid_json_and_duplicate_fields(self):
        for raw, reason in (
            (b'{"frames":', "JSON"),
            (b"\xff", "UTF-8"),
            (b'{"profile":"logan","profile":"kalina"}', "повтор поля"),
            (b'{"value":NaN}', "число"),
            (b"[]", "объект JSON"),
        ):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                self.assert_rejected(reason)

    def test_missing_file(self):
        code, out, err = self.run_replay()
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")
        self.assertIn("локальный файл", err)
        self.assertFalse(self.path.exists())

    def test_module_in_terminal(self):
        run = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "garage",
                "replay",
                "examples/logan-ok.json",
                "--at",
                "300",
            ],
            cwd=EXAMPLE.parents[1],
            capture_output=True,
            encoding="utf-8",
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        for label in ("Учебные данные", "1500 об/мин", "76 °C", "45 км/ч"):
            self.assertIn(label, run.stdout)
