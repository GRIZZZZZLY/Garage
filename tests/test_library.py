"""Проверки SQLite с закрытием и повторным открытием временной базы."""

import csv
import json
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from garage.config_source import load_config
from garage.library import Library, ROOT
from garage.source import load_recording
from garage.workshop import (
    WORK_TYPES,
    Work,
    export_csv,
    export_trip,
    initial,
    instruments,
    modules,
    segments,
    series,
    summary,
)


class LibraryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / "library.sqlite3"
        self.lib = Library(self.path)
        self.addCleanup(lambda: self.lib.close())
        self.enabled = load_config(ROOT / "config-examples/logan-enabled.json")

    def reopen(self):
        self.lib.close()
        self.lib = Library(self.path)

    def test_examples_are_validated_once_and_scoped(self):
        self.reopen()
        for profile in ("logan", "kalina"):
            car = self.lib.car(profile)
            self.assertEqual(len(car.trips()), 7)
            for row in car.trips():
                trip = car.trip(row["id"])
                original = load_recording(ROOT / "examples" / row["filename"])
                self.assertEqual(trip.record.frames, original.frames)
                self.assertEqual(trip.record.history_key, ("simulator", profile))
                self.assertEqual(trip.freeze is not None, original.scenario == "stored")
        self.assertEqual(list(self.lib.db.execute("PRAGMA foreign_key_check")), [])
        self.assertEqual(
            self.lib.db.execute("PRAGMA integrity_check").fetchone()[0], "ok"
        )

    def test_import_survives_without_original_and_no_duplicate(self):
        path = self.folder / "kalina.json"
        doc = json.loads((ROOT / "examples/logan-stored.json").read_bytes())
        doc["selected_s"] = 470
        path.write_text(json.dumps(doc), encoding="utf-8")
        car = self.lib.car("logan")
        first = car.import_trip(path)
        self.assertEqual(car.import_trip(path).id, first.id)
        self.assertEqual(len(car.trips()), 8)
        path.unlink()
        self.reopen()
        car = self.lib.car("logan")
        self.assertEqual(car.position(), (first.id, 470, 0))
        self.assertEqual(car.trip(first.id).freeze, doc["freeze"])
        self.assertEqual(car.trip(first.id).record.at().seconds, 470)
        self.assertEqual(len(self.lib.car("kalina").trips()), 7)

    def test_bad_imports_leave_position_and_history_unchanged(self):
        car = self.lib.car("logan")
        path = self.folder / "broken.json"
        pos = car.position()
        for variant in ("late", "source", "freeze"):
            doc = json.loads((ROOT / "examples/logan-stored.json").read_bytes())
            if variant == "late":
                doc["frames"][-1]["readings"][0]["value"] = 1
            elif variant == "source":
                doc["source"] = "usb"
            else:
                doc["freeze"]["rpm"] = True
            path.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(ValueError):
                car.import_trip(path)
        for bad in (
            ROOT / "config-examples/logan-initial.json",
            ROOT / "examples/kalina-ok.json",
        ):
            with self.assertRaises(ValueError):
                car.import_trip(bad)
        self.assertEqual((len(car.trips()), car.position()), (7, pos))

    def test_snapshots_and_last_view_per_car(self):
        logan = self.lib.car("logan")
        kalina = self.lib.car("kalina")
        other = kalina.position()[0]
        trip = logan.trips()[1]["id"]
        for n in range(24):
            logan.remember(trip, n * 10, 1, snapshot=True)
        with self.assertRaises(ValueError):
            kalina.remember(trip, 550, 2, snapshot=True)
        kalina.remember(other, 10, 2, snapshot=True)
        self.reopen()
        self.assertEqual(self.lib.last_profile(), "kalina")
        self.assertEqual(self.lib.car("logan").position(), (trip, 230, 1))
        self.assertEqual(
            [r["seconds"] for r in self.lib.car("logan").snapshots()],
            list(range(230, 30, -10)),
        )
        self.assertEqual(self.lib.car("kalina").position(), (other, 10, 2))
        self.assertEqual(len(self.lib.car("kalina").snapshots()), 1)
        with self.assertRaises(ValueError):
            self.lib.car("kalina").trip(trip)

    def test_work_history_and_reminders_survive(self):
        car = self.lib.car("logan")
        kind = WORK_TYPES[0]
        recent = Work(kind, "2026-03-01", 90000, 7500)
        car.add_work(recent)
        car.add_work(Work(kind, "2025-01-03", 80000, 10000))
        car.add_work(Work(WORK_TYPES[1], "2026-02-01", 89000, 1000))
        with self.assertRaises(ValueError):
            car.add_work(replace(recent, interval=9000))
        self.reopen()
        car = self.lib.car("logan")
        self.assertEqual(car.reminders(), {kind: 97500, WORK_TYPES[1]: 90000})
        latest = car.works()[0][0]
        other = self.lib.car("kalina")
        self.assertEqual(other.works(), [])
        with self.assertRaises(ValueError):
            other.remove_work(latest)
        car.remove_work(latest)
        self.assertEqual(car.reminders()[kind], 90000)

    def test_invalid_work(self):
        base = Work(WORK_TYPES[0], "2024-02-29", 0, 1)
        for data in (
            {"day": "2025-02-29"},
            {"day": "1899-12-31"},
            {"km": -1},
            {"km": True},
            {"kind": "unknown"},
            {"interval": 0},
            {"interval": 1_000_000},
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                replace(base, **data)

    def test_backup_previous_events_and_modules(self):
        car = self.lib.car("logan")
        baseline = car.config()
        car.apply(self.enabled, "Применено", expected=baseline)
        car.backup()
        self.reopen()
        car = self.lib.car("logan")
        self.assertEqual(car.config(), self.enabled)
        self.assertEqual(car.config(previous=True), baseline)
        self.assertEqual(len(car.events()[0][2].changes), 5)
        before, after = modules(baseline), modules(car.config())
        self.assertEqual([x[:3] for x in before], [x[:3] for x in after])
        self.assertIn("45 с", after[1][-1])
        self.assertIn("100 %", after[2][-1])
        copy_id = car.backups()[0]["id"]
        other = self.lib.car("kalina")
        self.assertEqual(other.config(), initial("kalina"))
        self.assertEqual(other.backups(), [])
        self.assertEqual(other.events(), [])
        with self.assertRaises(ValueError):
            other.copy(copy_id)
        with self.assertRaises(ValueError):
            other.apply(self.enabled, "Ошибка", expected=other.config())
        car.apply(car.config(previous=True), "Возврат", expected=car.config())
        self.assertEqual(car.config(), baseline)
        car.apply(car.copy(copy_id), "Восстановление", expected=baseline)
        self.assertEqual(car.config(), self.enabled)

    def test_limits_and_stale_preview(self):
        car = self.lib.car("logan")
        original = car.config()
        for i in range(32):
            car.backup()
            car.apply(
                original if i % 2 else self.enabled, "Изменено", expected=car.config()
            )
        self.assertFalse(car.apply(original, "Повтор", expected=original))
        with self.assertRaises(ValueError):
            car.apply(self.enabled, "Просрочено", expected=self.enabled)
        self.assertEqual((len(car.events()), len(car.backups())), (30, 10))
        self.assertEqual(car.config(), original)

    def test_event_failure_rolls_back_settings(self):
        car = self.lib.car("logan")
        self.lib.db.execute(
            "CREATE TRIGGER stop BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'test'); END;"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            car.apply(self.enabled, "Проверка", expected=car.config())
        self.reopen()
        car = self.lib.car("logan")
        self.assertEqual(car.config(), initial("logan"))
        self.assertIsNone(car.config(previous=True))
        self.assertEqual(car.events(), [])

    def test_foreign_db_not_modified(self):
        path = self.folder / "other.sqlite3"
        other = sqlite3.connect(path)
        other.execute("CREATE TABLE unrelated(id INTEGER)")
        other.close()
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            Library(path)
        self.assertEqual(path.read_bytes(), before)

    def test_initialization_failure_can_retry(self):
        path = self.folder / "retry.sqlite3"
        with patch("garage.library.ROOT", self.folder), self.assertRaises(ValueError):
            Library(path)
        retry = Library(path)
        self.addCleanup(retry.close)
        self.assertEqual(len(retry.car("logan").trips()), 7)

    def test_export_whole_record_and_no_overwrite(self):
        car = self.lib.car("kalina")
        trip = car.import_trip(ROOT / "examples/kalina-stored.json")
        dest = self.folder / "trip.json"
        export_trip(dest, trip.record, 450, trip.freeze)
        self.assertEqual(load_recording(dest).frames, trip.record.frames)
        self.assertEqual(load_recording(dest).selected_s, 450)
        self.assertEqual(json.loads(dest.read_bytes())["freeze"], trip.freeze)
        with self.assertRaises(FileExistsError):
            export_trip(dest, trip.record, 0, None)
        self.assertEqual(load_recording(dest).selected_s, 450)
        csv_path = self.folder / "trip.csv"
        export_csv(csv_path, trip.record)
        with csv_path.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 366)
        self.assertEqual(rows[3]["value"], "P0301")
        self.assertEqual(rows[-1]["profile"], "kalina")


class CalculationsTest(unittest.TestCase):
    def test_gaps_and_summary(self):
        rec = load_recording(ROOT / "examples/logan-timeout.json")
        totals = summary(series(rec, 0))
        self.assertEqual(
            (totals.count, totals.missing, totals.minimum, totals.maximum),
            (30, 31, 810, 2530),
        )
        self.assertEqual(summary((0, None, 20)).average, 10)
        self.assertIsNone(summary((None, None)).average)
        self.assertEqual(
            segments((0, 10, None, None, 9)), [[(0, 0), (1, 10)], [(4, 9)]]
        )
        self.assertEqual(segments((None,)), [])

    def test_instruments(self):
        rec = load_recording(ROOT / "examples/kalina-timeout.json")
        enabled = load_config(ROOT / "config-examples/kalina-enabled.json")
        self.assertEqual(instruments(rec, 290, initial("kalina").settings), [])
        labels = instruments(rec, 290, enabled.settings)
        self.assertIn("75 °C", labels[1])
        self.assertIn("04:50", labels[2])
        for item in instruments(rec, 300, enabled.settings)[:2]:
            self.assertIn("—", item)
