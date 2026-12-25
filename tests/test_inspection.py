"""Сверка Garage 1.0 в отдельном временном журнале. Данные полностью искусственные."""

import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from garage.engine import read_basic
from garage.engine_log import session_row, session_rows
from garage.inspection import (
    eligible,
    progress,
    review_text,
    save_review,
    save_vehicle,
    saved_review,
    vehicle,
)
from garage.library import ROOT
from garage.usb import UsbError
from garage.usb_report import export_session, replay

if __package__:
    from . import test_engine as previous, test_basic
else:
    import test_engine as previous
    import test_basic

MATCH = {
    "address": "7E8",
    "pid": "010C",
    "instrument": "Прибор для испытаний",
    "reference": "1500",
    "tolerance": "0",
    "confirmed": True,
    "codes": {"03": "P0301", "07": "P0133", "0A": "нет"},
}


class Base(previous.Base):
    def setUp(self):
        super().setUp()
        test_basic.responses(self.dev)

    def scan(self, profile="logan"):
        read_basic(
            "COM12",
            38400,
            profile,
            confirmed=True,
            vehicle_confirmed=True,
            basic_confirmed=True,
        )
        return session_row(profile)

    def verify(self, record, **kw):
        return save_review(record["profile"], record["id"], **(MATCH | kw))

    def status(self, profile="logan"):
        return progress(profile, session_rows(profile))

    def export(self, record):
        export_session(record["profile"], self.dir, record["id"])


class InspectionTest(Base):
    def test_blank_profiles_and_no_side_effects(self):
        for p in ("logan", "kalina"):
            self.assertEqual(vehicle(p), {})
            self.assertEqual(self.status(p), "Не проверено")
            self.assertEqual(session_rows(p), [])
        self.assertFalse(self.log.exists())
        self.load.assert_not_called()

    def test_profile_before_any_session(self):
        fields = {
            "year": "2015",
            "engine": "Тест",
            "ecu": "Блок 1",
            "source": "Тестовая карта",
        }
        save_vehicle("kalina", fields)
        self.assertEqual(vehicle("kalina"), fields)
        self.assertEqual(vehicle("logan"), {})
        self.assertEqual(self.status("kalina"), "Не проверено")
        self.load.assert_not_called()
        self.scan("kalina")
        self.assertEqual(vehicle("kalina"), fields)

    def test_unsupported_requires_manual_documented_evidence(self):
        with self.assertRaises(UsbError):
            save_vehicle("kalina", {}, unsupported=True)
        save_vehicle(
            "kalina",
            {"ecu": "Блок 1", "source": "Тестовый справочник"},
            unsupported=True,
        )
        self.assertIn("Не поддерживается", self.status("kalina"))
        self.assertTrue(vehicle("kalina")["unsupported_on"])
        self.scan("kalina")
        self.assertIn("расходится", self.status("kalina"))
        with self.assertRaises(UsbError):
            self.verify(session_row("kalina"))
        self.assertEqual(self.status(), "Не проверено")

    def test_bad_card_is_not_written(self):
        for bad in (
            {"year": "202"},
            {"engine": "12345678901234567"},
            {"software": "1"},
            {"ecu": "T", "source": " "},
            {"other": "name"},
            {"market": "x" * 81},
        ):
            with self.subTest(bad=bad), self.assertRaises(UsbError):
                save_vehicle("logan", bad)
        self.assertFalse(self.log.exists())
        self.load.assert_not_called()

    def test_old_log_has_no_migration_on_open(self):
        record = self.scan()
        before = self.log.read_bytes()
        self.assertIn("Получен ответ", self.status())
        self.assertIsNone(saved_review(record))
        self.assertEqual(self.log.read_bytes(), before)
        save_vehicle("logan", {"generation": "II"})
        with closing(sqlite3.connect(self.log)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(
                db.execute("SELECT summary FROM sessions").fetchone()[0],
                record["summary"],
            )

    def test_two_independent_cars_and_roundtrip(self):
        logan = self.scan()
        kalina = self.scan("kalina")
        self.load.reset_mock()
        for r in (logan, kalina):
            self.assertTrue(self.verify(r)[0])
            self.assertIn("сохраните отчёт", self.status(r["profile"]))
            self.export(r)
            self.assertIn("Проверено по эталону", self.status(r["profile"]))
            if r is logan:
                self.assertIn("Получен ответ", self.status("kalina"))
            (folder,) = self.dir.glob(f"Garage-{r['profile']}-*")
            record = folder / "record.json"
            self.assertIn("P0301", replay(record, profile=r["profile"]))
            doc = json.loads(record.read_text(encoding="utf-8"))
            self.assertEqual(doc["profile"], r["profile"])
            self.assertEqual(doc["source"], "usb")
            report = (folder / "report.html").read_text(encoding="utf-8")
            self.assertIn("Ограничения", report)
            self.assertIn("Проверено по эталону", report)
            self.assertNotIn("Прибор для испытаний", report + str(doc))
            self.assertNotIn("COM12", report + str(doc))
        self.load.assert_not_called()

    def test_older_record_remains_exportable(self):
        old = self.scan()
        self.dev.responses["010C"] = b"7E8 04 41 0C 0F A0"
        latest = self.scan()
        self.assertNotEqual(old["id"], latest["id"])
        self.assertIn("1000 об/мин", session_rows("logan")[0]["summary"])
        self.export(old)
        (file,) = self.dir.glob("Garage-*/record.json")
        self.assertIn("1500 об/мин", replay(file))

    def test_wrong_profile_and_address_refused(self):
        row = self.scan()
        self.assertIsNone(session_row("kalina", row["id"]))
        with self.assertRaises(UsbError):
            save_review("kalina", row["id"], **MATCH)
        with self.assertRaises(UsbError):
            export_session("kalina", self.dir, row["id"])
        for address in ("7E9", "7EA", ""):
            with self.assertRaises(UsbError):
                self.verify(row, address=address)
        self.assertIsNone(saved_review(row))

    def test_no_assumption_from_unavailable_groups(self):
        self.dev.responses["03"] = b"NO DATA"
        row = self.scan()
        self.assertEqual(row["status"], "partial")
        with self.assertRaises(UsbError):
            self.verify(row)
        passed, text = self.verify(row, codes={"07": "P0133", "0A": "нет"})
        self.assertTrue(passed)
        self.assertIn("03 · нет данных", text)

    def test_cannot_confirm_without_codes_or_live_data(self):
        for cmd in ("03", "07", "0A"):
            self.dev.responses[cmd] = b"NO DATA"
        with self.assertRaises(UsbError):
            self.verify(self.scan())
        test_basic.responses(self.dev)
        for cmd in ("0105", "010C", "010D"):
            self.dev.responses[cmd] = b"NO DATA"
        with self.assertRaises(UsbError):
            eligible(self.scan())

    def test_cancel_or_error_cannot_confirm(self):
        self.dev.responses["020000"] = None
        with self.assertRaises(UsbError):
            self.scan()
        with self.assertRaises(UsbError):
            self.verify(session_row("logan"))
        self.assertNotIn("Проверено", self.status())

    def test_map_only_cannot_confirm(self):
        self.dev.responses["0120"] = b"7E8 06 41 20 80 00 00 00"
        self.run_scan()
        with self.assertRaises(UsbError):
            self.verify(session_row("logan"))
        self.assertIn("Получен ответ", self.status())

    def test_requires_confirmation_valid_values_and_explicit_empty(self):
        row = self.scan()
        for kw in (
            {"instrument": ""},
            {"confirmed": 1},
            {"confirmed": False},
            {"reference": "NaN"},
            {"reference": "-1"},
            {"reference": "16384"},
            {"tolerance": "-1"},
            {"codes": {}},
            {"codes": MATCH["codes"] | {"0A": ""}},
            {"codes": MATCH["codes"] | {"0A": "P0000"}},
            {"codes": MATCH["codes"] | {"07": "P0133 P0133"}},
        ):
            with self.subTest(kw=kw), self.assertRaises(UsbError):
                self.verify(row, **kw)
        self.assertIsNone(saved_review(row))

    def test_mismatch_and_explicit_tolerance(self):
        row = self.scan()
        self.assertFalse(self.verify(row, reference="1500,25")[0])
        self.assertIn("Расхождение", self.status())
        self.assertTrue(self.verify(row, reference="1500,25", tolerance="0.25")[0])
        self.export(row)
        self.assertIn("Проверено по эталону", self.status())
        self.assertFalse(self.verify(row, codes=MATCH["codes"] | {"03": "нет"})[0])
        self.assertIn("Расхождение", self.status())
        self.assertTrue(self.verify(row)[0])
        self.assertIn("сохраните отчёт", self.status())

    def test_vehicle_change_invalidates_badge_and_comparison(self):
        row = self.scan()
        self.verify(row)
        self.export(row)
        save_vehicle("logan", {"engine": "Другой"})
        self.assertIn("нужна сверка", self.status())
        new = self.scan()
        self.verify(new)
        self.assertIn("сопоставимой сверки нет", review_text(new)[0])

    def test_same_block_changes_by_group_only(self):
        self.verify(self.scan())
        self.dev.responses["03"] = b"7E8 04 43 01 04 20\r7E9 02 43 00"
        self.dev.responses["07"] = b"NO DATA"
        new = self.scan()
        self.verify(new, codes={"03": "P0420", "0A": "нет"})
        text, _ = review_text(new)
        self.assertIn("появились в группе — P0420", text)
        self.assertIn("Не повторились — P0301", text)
        self.assertIn("07 · сравнение недоступно", text)
        self.assertNotIn("P0133", text)

    def test_other_block_and_protocol_not_compared(self):
        self.verify(self.scan())
        next_row = self.scan()
        self.verify(
            next_row,
            pid="010D",
            address="7E9",
            reference="0",
            codes={"03": "нет", "07": "нет", "0A": "нет"},
        )
        self.assertIn("сопоставимой сверки нет", review_text(next_row)[0])
        self.dev.responses["ATDPN"] = b"A8"
        third = self.scan()
        self.verify(third)
        self.assertIn("сопоставимой сверки нет", review_text(third)[0])

    def test_failed_export_does_not_confirm(self):
        row = self.scan()
        self.verify(row)
        with (
            patch("garage.usb_report.read_json", return_value={}),
            self.assertRaises(UsbError),
        ):
            self.export(row)
        self.assertIn("сохраните отчёт", self.status())

    def test_replay_boundaries(self):
        sample = ROOT / "qa" / "obd-sample.json"
        with self.assertRaises(UsbError):
            replay(sample, profile="kalina")
        row = self.scan()
        self.export(row)
        (file,) = self.dir.glob("Garage-*/record.json")
        with self.assertRaises(UsbError):
            replay(file, example=True)
        self.assertIn("Получен ответ", self.status())


@unittest.skipIf(previous.tk is None, "Нет Tkinter")
class WindowTest(Base):
    def setUp(self):
        super().setUp()
        from garage.app import GarageApp
        from garage.library import Library

        try:
            self.root = previous.tk.Tk()
        except previous.tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda t, e, tb: self.errors.append(e)
        self.lib = self.enterContext(closing(Library(self.dir / "training.sqlite3")))
        self.app = GarageApp(self.root, self.lib, inspections=True)
        self.addCleanup(self.app.close)
        self.root.update()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_window_idle_and_examples_do_not_touch_log(self):
        for profile in ("kalina", "logan"):
            self.app.switch(profile)
            page = self.app.inspections
            page.check()
            self.assertIn("Порты не запрашивались", page.result.get("1.0", "end"))
            page.help()
            page.example()
            self.assertIn("УЧЕБНЫЕ ДАННЫЕ", page.result.get("1.0", "end"))
            self.assertIn("1500 об/мин", page.result.get("1.0", "end"))
            self.assertEqual(page.verify["state"], "disabled")
            self.assertEqual(page.save["state"], "disabled")
            self.assertIsNone(page.selected)
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_window_record_cannot_verify_even_from_usb_file(self):
        self.export(self.scan())
        page = self.app.inspections
        page.refresh()
        self.assertEqual(page.verify["state"], "normal")
        self.load.reset_mock()
        (file,) = self.dir.glob("Garage-*/record.json")
        with patch(
            "garage.inspection_ui.filedialog.askopenfilename", return_value=str(file)
        ):
            page.open_record()
        self.assertIsNone(page.selected)
        self.assertEqual(page.verify["state"], "disabled")
        self.assertIn("Из файла", page.result.get("1.0", "end"))
        self.assertIsNone(saved_review(session_row("logan")))
        self.load.assert_not_called()

    def test_window_review_export_and_reopen(self):
        from garage.inspection_ui import ReviewDialog

        first = self.scan()
        self.scan()
        self.load.reset_mock()
        page = self.app.inspections
        page.refresh(first["id"])
        self.assertEqual(page.select.current(), 1)
        changes = self.lib.db.total_changes
        form = ReviewDialog(page, page.selected)
        self.assertEqual(form.address.current(), -1)
        form.address.current(0)
        form.change_block()
        form.instrument.insert(0, "Стенд")
        form.reference.insert(0, "1500")
        for key, text in MATCH["codes"].items():
            form.codes[key].insert(0, text)
        form.confirm.set(True)
        with patch("garage.inspection_ui.text_window") as info:
            form.commit()
            self.assertIn("Проверено по эталону", info.call_args.args[-1])
        with (
            patch(
                "garage.inspection_ui.filedialog.askdirectory",
                return_value=str(self.dir),
            ),
            patch("garage.inspection_ui.messagebox.showinfo"),
        ):
            page.save.invoke()
        self.assertEqual(page.selected["id"], first["id"])
        self.assertIn("Проверено по эталону", page.cards["logan"]["text"])
        self.assertEqual(page.cards["kalina"]["text"], "Не проверено")
        self.assertEqual(self.lib.db.total_changes, changes)
        self.app.navigate(0)
        self.app.navigate(6)
        self.assertIn(
            "Проверено по эталону", self.app.inspections.cards["logan"]["text"]
        )
        self.load.assert_not_called()

    def test_form_clears_inputs_on_block_change(self):
        from garage.inspection_ui import ReviewDialog

        form = ReviewDialog(self.app.inspections, self.scan())
        form.address.current(0)
        form.change_block()
        form.reference.insert(0, "123")
        form.confirm.set(True)
        form.address.current(1)
        form.change_block()
        self.assertEqual(form.queries, ["010D"])
        self.assertFalse(form.confirm.get())
        self.assertFalse(form.reference.get())
        form.win.destroy()
