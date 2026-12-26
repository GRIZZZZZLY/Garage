"""Перенос и история. Все файлы и транспорт создаются внутри теста."""

from contextlib import closing, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
import sqlite3
from unittest.mock import patch

from garage import engine_log as log, history as h, log_schema
from garage.__main__ import main
from garage.engine import Session
from garage.inspection import save_vehicle, saved_review, review_text
from garage.usb import UsbError
from garage.usb_report import decode, export_session, replay, session_data

if __package__:
    from .test_inspection import Base
else:
    from test_inspection import Base


def contents(path):
    with closing(sqlite3.connect(path)) as db:
        return (
            db.execute("PRAGMA user_version").fetchone()[0],
            *[
                db.execute(f"SELECT * FROM {name}").fetchall()
                for name in ("sessions", "vehicles", "inspections")
            ],
        )


class Migration(Base):
    def old(self):
        save_vehicle("logan", {"year": "2015", "engine": "1.6", "trim": "Подпись"})
        row = self.scan()
        self.verify(row)
        self.export(row)
        self.scan("kalina")
        return contents(self.log)

    def test_backup_integrity_old_rows_and_restore(self):
        v, rows, cards, proofs = self.old()
        self.assertEqual((v, proofs[0][-1]), (1, 1))
        self.load.reset_mock()
        before = self.log.read_bytes()
        self.assertEqual(len(h.catalog()[1]), 2)
        self.assertEqual(self.log.read_bytes(), before)
        backup = log.migrate()
        self.assertEqual(contents(backup), (v, rows, cards, proofs))
        self.assertEqual(
            contents(self.log),
            (2, [r + (None, "legacy", "usb", None, "") for r in rows], cards, proofs),
        )
        self.assertIsNone(log.migrate())
        self.assertEqual(len(list(self.dir.glob("*before-v2*"))), 1)
        self.assertEqual(saved_review(log.exact_session(1))["address"], "7E8")
        self.assertEqual(h.catalog()[0][1].engine, "1.6")
        self.assertEqual(log.exact_session(1)["binding"], "legacy")
        restored = self.dir / "restored.sqlite3"
        log_schema.recover(backup, restored)
        self.assertEqual(contents(restored), (v, rows, cards, proofs))
        with patch("garage.engine_log.DATABASE", restored):
            self.assertEqual(log.exact_session(1)["details"], rows[0][7])
            self.assertEqual(saved_review(log.exact_session(1))["address"], "7E8")
        with self.assertRaises(UsbError):
            log_schema.recover(backup, self.log)
        self.load.assert_not_called()

    def test_rollback_after_replacing_tables(self):
        old = self.old()
        convert = log_schema._convert

        def fail(db, version):
            convert(db, version)
            raise sqlite3.OperationalError("прерывание")

        with patch.object(log_schema, "_convert", fail), self.assertRaises(UsbError):
            log.migrate()
        self.assertEqual(contents(self.log), old)
        self.assertEqual(contents(next(self.dir.glob("*before-v2*"))), old)
        self.assertIsNotNone(log.migrate())

    def test_committed_wal_pages_in_backup(self):
        self.old()
        with closing(sqlite3.connect(self.log)) as writer:
            self.assertEqual(
                writer.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal"
            )
            writer.execute("PRAGMA wal_autocheckpoint=0")
            with writer:
                writer.execute(
                    "UPDATE sessions SET summary='Последняя запись' WHERE id=2"
                )
            self.assertTrue(self.log.with_name(self.log.name + "-wal").stat().st_size)
            backup = log.migrate()
            self.assertEqual(contents(backup)[1][-1][-1], "Последняя запись")
            self.assertEqual(log.exact_session(2)["summary"], "Последняя запись")

    def test_recover_exclusive_local_only(self):
        self.old()
        copy = self.dir / "new.sqlite3"
        with self.assertRaises(UsbError):
            log_schema.recover(self.log, self.dir / "COM12.sqlite3")
        copy.with_name(copy.name + "-wal").write_bytes(b"remains")
        with self.assertRaises(UsbError):
            log_schema.recover(self.log, copy)
        self.assertFalse(copy.exists())

    def test_failed_backup_and_concurrent_update(self):
        original = self.old()
        with (
            patch.object(log_schema, "copy_database", side_effect=OSError()),
            self.assertRaises(UsbError),
        ):
            log.migrate()
        self.assertEqual(contents(self.log), original)
        backup = log_schema.copy_database

        def race(*args):
            backup(*args)
            with closing(sqlite3.connect(self.log)) as other, other:
                other.execute(
                    "UPDATE sessions SET summary='Вторая программа' WHERE id=1"
                )

        with (
            patch.object(log_schema, "copy_database", race),
            self.assertRaises(UsbError),
        ):
            log.migrate()
        self.assertEqual(contents(self.log)[0], 1)
        self.assertEqual(log.exact_session(1)["summary"], "Вторая программа")

    def test_locked_journal(self):
        original = self.old()
        with closing(sqlite3.connect(self.log)) as lock:
            lock.execute("BEGIN EXCLUSIVE")
            with self.assertRaises(UsbError):
                log.migrate()
            lock.rollback()
        self.assertEqual(contents(self.log), original)

    def test_wrong_version_wrong_application_and_damage(self):
        self.old()
        for pragma in ("user_version=99", "user_version=1", "application_id=1234"):
            with closing(sqlite3.connect(self.log)) as db:
                db.execute("PRAGMA " + pragma)
            if pragma == "user_version=1":
                continue
            before = self.log.read_bytes()
            with self.assertRaises(UsbError):
                log.migrate()
            self.assertEqual(before, self.log.read_bytes())
        for data in (b"broken", b""):
            self.log.write_bytes(data)
            with self.assertRaises(UsbError):
                h.save_card(name="Logan")
            self.assertEqual(self.log.read_bytes(), data)
        self.assertFalse(list(self.dir.glob("*before-v2*")))

    def test_no_profile_reservation_exists_before_io_without_lock(self):
        session = Session(None)
        with log.journal(session):
            self.assertIsNotNone(session.session_id)
            with closing(sqlite3.connect(self.log, timeout=0)) as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT id,profile,vehicle_id,status FROM sessions"
                ).fetchone()
                self.assertEqual(row, (session.session_id, None, None, "interrupted"))
                db.rollback()
            session.status = "cancelled"
        self.assertEqual(log.exact_session(session.session_id)["status"], "cancelled")
        self.load.assert_not_called()


class History(Base):
    def test_unbound_in_tk_and_in_cli(self):
        import gc
        import tkinter as tk
        from garage.app import GarageApp
        from garage.library import Library

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        root.withdraw()
        lib = self.enterContext(closing(Library(self.dir / "training.sqlite3")))
        app = GarageApp(root, lib, inspections=True)
        # Циклические ссылки виджетов освобождаем в том же потоке, где создан Tk.
        self.addCleanup(gc.collect)
        self.addCleanup(app.close)
        with log.journal(Session(None)):
            pass
        h.save_memo(1, "Нет подтверждения")
        page = app.inspections
        page.toggle_log()
        self.assertEqual(page.selected["id"], 1)
        self.assertIn("Нет подтверждения", page.result.get("1.0", "end"))
        self.assertEqual(page.verify["state"], "disabled")
        page.toggle_log()
        self.assertIsNone(page.selected)
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["history", "list", "--unbound"]), 0)
        self.assertIn("Без привязки", out.getvalue())
        self.load.assert_not_called()

    def test_unlabelled_review_and_reexport(self):
        row = self.scan()
        log.migrate()
        with closing(sqlite3.connect(self.log)) as db, db:
            db.execute(
                "UPDATE sessions SET profile=NULL,binding='none' WHERE id=?",
                (row["id"],),
            )
        row = log.exact_session(row["id"])
        self.verify(row)
        self.export(row)
        self.assertEqual(saved_review(row)["address"], "7E8")
        data = json.loads(
            next(self.dir.glob("Garage-*/record.json")).read_text(encoding="utf-8")
        )
        self.assertEqual((data["format"], data["profile"]), ("garage.obd.v2", None))
        self.assertEqual(contents(self.log)[-1][0][-1], 1)

    def test_two_same_models_assignment_history_and_mileage(self):
        first = self.scan()["id"]
        one = h.save_card(name="Logan", km=123, year="2015")
        two = h.save_card(name="Logan", km=456)
        h.bind(first, one)
        h.save_card(one, name="Logan", km=789, engine="1.6")
        h.bind(first, one)
        self.assertEqual(log.exact_session(first)["km"], 123)
        other = self.scan()["id"]
        self.assertIsNone(log.exact_session(other)["vehicle_id"])
        self.assertIn("7E8", log.exact_session(other)["details"])
        h.bind(other, two)
        self.assertEqual(
            [r.session_id for r in h.filtered(h.catalog()[1], vehicle=one)], [first]
        )
        h.bind(first, two)
        h.bind(first)
        self.assertIsNone(log.exact_session(first)["vehicle_id"])
        self.assertEqual(
            [r["new_vehicle"] for r in h.binding_history(first)], [one, two, None]
        )
        self.assertEqual(log.exact_session(other)["vehicle_id"], two)
        with self.assertRaises(UsbError):
            h.bind(other, 9999)
        self.assertEqual(log.exact_session(other)["vehicle_id"], two)

    def test_search_notes_and_cli(self):
        sid = self.scan()["id"]
        car = h.bind(sid, new={"name": "  Первый автомобиль  ", "km": 0})
        h.save_memo(sid, " Вибрация\nна холодную  ")
        cards, rows = h.catalog()
        self.assertEqual(cards[car].name, "Первый автомобиль")
        self.assertEqual(
            log.session_name(log.session_rows("logan")[0]), "Первый автомобиль"
        )
        for text in (
            "автомобиль",
            "ВИБРАЦИЯ",
            "P0301",
            rows[0].date,
            rows[0].started[:10],
        ):
            self.assertEqual(h.filtered(rows, text, car), rows)
        self.assertFalse(h.filtered(rows, vehicle=None))
        self.load.reset_mock()
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["history", "list", "--find", "P0133"]), 0)
            self.assertEqual(main(["history", "view", str(sid)]), 0)
        self.assertIn("Вибрация", out.getvalue())
        h.save_memo(sid, " " * 5)
        self.assertEqual(log.exact_session(sid)["memo"], "")
        self.load.assert_not_called()

    def test_limits(self):
        self.assertEqual(
            h.validate_card("А" * 45, 9999999, "2030", "А" * 35)[0], "А" * 45
        )
        for args in [
            ("  ",),
            ("А" * 46,),
            ("А", True),
            ("А", -1),
            ("А", 0.5),
            ("А", 10000000),
            ("А", 0, "1949"),
            ("А", 0, "20a0"),
            ("А", 0, "", "Д" * 36),
        ]:
            with self.assertRaises(UsbError):
                h.validate_card(*args)
        with self.assertRaises(UsbError):
            h.save_memo(1, "А" * 801)
        self.assertFalse(self.log.exists())

    def test_unlabelled_export_and_v1_strictness(self):
        old = self.scan()
        self.verify(old)
        sid = old["id"]
        h.bind(sid, new={"name": "Личная подпись"})
        h.save_memo(sid, "Скрытый текст")
        row = log.exact_session(sid)
        self.assertIsNone(saved_review(row))
        self.assertIn("Привязка изменена", review_text(row)[0])
        doc = session_data(row)
        self.assertEqual((doc["format"], doc["profile"]), ("garage.obd.v2", None))
        self.assertEqual(decode(doc).results["03"]["7E8"]["value"], ["P0301"])
        for bad in (
            doc | {"format": "garage.obd.v1"},
            doc | {"profile": "logan"},
            doc | {"source": "fixture"},
            doc | {"vehicle_id": 1},
        ):
            with self.assertRaises(UsbError):
                decode(bad)
        export_session("logan", self.dir, sid)
        path = next(self.dir.glob("Garage-*/record.json"))
        for text in (path.read_text(encoding="utf-8"), replay(path)):
            self.assertNotIn("Личная подпись", text)
            self.assertNotIn("Скрытый текст", text)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), doc)
        for kind in ("session", "trip", "config"):
            with self.assertRaisesRegex(UsbError, "прототипа"):
                decode({"format": f"garage.prototype.{kind}.1"})

    def test_comparison_guards_and_partial(self):
        first = self.scan()
        a = h.bind(first["id"], new={"name": "Одинаковое имя"})
        self.dev.responses["07"] = b"NO DATA"
        last = self.scan()
        b = h.bind(last["id"], new={"name": "Одинаковое имя"})
        after, before = h.catalog()[1]
        self.assertNotEqual(a, b)
        self.assertFalse(h.compatible(before, after, "7E8"))
        h.bind(last["id"], a)
        after, before = h.catalog()[1]
        for field, value in (
            ("source", "fixture"),
            ("protocol", "5"),
            ("origin", "file"),
            ("vehicle_id", None),
            ("started", before.started),
            ("started", "неизвестно"),
        ):
            with self.assertRaises(UsbError):
                h.differences(before, replace(after, **{field: value}), "7E8")
        self.assertFalse(h.compatible(after, before, "7E8"))
        self.assertFalse(h.compatible(before, after, "7EA"))
        lines = " ".join(h.differences(before, after, "7E8"))
        self.assertIn("P0301 повторился", lines)
        self.assertIn("07 · сравнение недоступно", lines)
        self.assertNotIn("P0133 не повторился", lines)
        self.assertNotIn("P0301", " ".join(h.differences(before, after, "7E9")))
