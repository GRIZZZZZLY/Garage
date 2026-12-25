"""Сравнение учебных сеансов и проверка минимального состава отчёта."""

import io
import json
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from garage.__main__ import main
from garage.library import Library, ROOT, read_trip
from garage.report import (
    change_text,
    compare_sessions,
    conclusion,
    delta,
    nearest,
    observe,
    result,
)
from garage.report_html import render_html, save_report
from garage.workshop import WORK_TYPES, Work

try:
    import tkinter as tk
    from garage.app import GarageApp
except ImportError:
    tk = None

EXAMPLES = ROOT / "examples"


def sample(scenario, profile="logan", at=None):
    return observe(read_trip(EXAMPLES / f"{profile}-{scenario}.json"), at)


def cli(first, second, out, *extra):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(
            [
                "report",
                str(first),
                str(second),
                "--for",
                "owner",
                "--output",
                str(out),
                *map(str, extra),
            ]
        )
    return code, stdout.getvalue(), stderr.getvalue()


class ComparisonTest(unittest.TestCase):
    def test_new_and_no_longer_observed(self):
        for car in ("logan", "kalina"):
            a, b = sample("ok", car), sample("stored", car)
            self.assertEqual(compare_sessions(a, b).changes[0].kind, "new")
            reverse = compare_sessions(b, a)
            self.assertEqual(reverse.changes[0].kind, "not_observed")
            self.assertIn("не подтверждает", conclusion(reverse))

    def test_repeated_code_changed_group(self):
        report = compare_sessions(sample("pending"), sample("stored"))
        self.assertEqual(len(report.changes), 1)
        item = report.changes[0]
        self.assertEqual(
            (item.code, item.kind, item.before, item.after),
            ("P0301", "repeated", ("07",), ("03",)),
        )
        self.assertIn("ожидающий → сохранённый", change_text(item))

    def test_repeated_code_same_group(self):
        item = compare_sessions(sample("stored", at=290), sample("stored")).changes[0]
        self.assertEqual(item.kind, "repeated")
        self.assertEqual(item.before, item.after)

    def test_deduplicate_across_three_groups(self):
        from garage.decoder import decode

        a = sample("ok")
        rows = a.frame.readings[:3] + (
            decode("03", "43 02 03 01 03 01"),
            decode("07", "47 01 03 01"),
            decode("0A", "4A 02 03 01 01 00"),
        )
        b = replace(a, frame=replace(a.frame, readings=rows))
        changes = compare_sessions(a, b).changes
        self.assertEqual([x.code for x in changes], ["P0100", "P0301"])
        self.assertEqual(changes[1].after, ("03", "07", "0A"))

    def test_partial_dtc_sets_are_inconclusive(self):
        for scene in ("nodata", "broken", "timeout"):
            with self.subTest(scene=scene):
                a, b = sample(scene), sample("stored")
                self.assertEqual(
                    compare_sessions(a, b).changes[0].kind, "unknown_before"
                )
                self.assertEqual(
                    compare_sessions(b, a).changes[0].kind, "unknown_after"
                )
                self.assertNotIn(
                    "три пустых", conclusion(compare_sessions(sample("ok"), a))
                )

    def test_unavailable_sensor_does_not_hide_codes(self):
        report = compare_sessions(sample("unsupported"), sample("pending"))
        self.assertEqual(report.changes[0].kind, "new")
        self.assertEqual(
            report.unavailable, ("А · Температура ОЖ — не поддерживается",)
        )
        self.assertEqual(
            delta(report.before.frame.readings[1], report.after.frame.readings[1]), "—"
        )

    def test_incompatible_sessions(self):
        a = sample("ok")
        for b in (
            sample("pending", "kalina"),
            replace(a, source="usb"),
            replace(a, ecu="other"),
            replace(a, frame=replace(a.frame, readings=a.frame.readings[:-1])),
        ):
            with self.assertRaises(ValueError):
                compare_sessions(a, b)

    def test_times_and_timeout(self):
        a, b = sample("timeout", at=290), sample("timeout")
        with self.assertRaises(ValueError):
            compare_sessions(a, a, same_trip=True)
        report = compare_sessions(a, b, same_trip=True)
        self.assertEqual(len(report.unavailable), 6)
        self.assertIn("не ответил", conclusion(report))
        html = render_html(report, "owner")
        for phrase in ("Две отметки одной поездки", "04:50", "05:00", "Обрыв связи"):
            self.assertIn(phrase, html)

    def test_changes_preserve_precision_and_zero(self):
        a, b = sample("ok", at=290), sample("ok")
        self.assertEqual(delta(a.frame.readings[0], b.frame.readings[0]), "-78 об/мин")
        self.assertEqual(delta(a.frame.readings[1], b.frame.readings[1]), "+1 °C")
        self.assertEqual(result(sample("ok", at=0).frame.readings[2]), "0 км/ч")
        self.assertEqual(
            result(replace(a.frame.readings[0], value=1500.25)), "1 500,25 об/мин"
        )

    def test_nearest_with_tied_jobs(self):
        text = nearest(dict(zip(WORK_TYPES, (97500, 101000, 97500))))
        self.assertIn("97 500 км", text)
        self.assertIn(WORK_TYPES[0], text)
        self.assertIn(WORK_TYPES[2], text)
        self.assertNotIn(WORK_TYPES[1], text)
        self.assertNotEqual(nearest(None), nearest({}))


class ExportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "report.html"
        self.first = EXAMPLES / "logan-ok.json"
        self.second = EXAMPLES / "logan-stored.json"

    def test_two_audiences(self):
        report = compare_sessions(sample("pending"), sample("stored"))
        owner = render_html(report, "owner")
        service = render_html(report, "service")
        for html in (owner, service):
            for name in (
                "Учебные данные",
                "Симулятор",
                "Renault Logan II",
                "Повторный",
                "P0301",
                "Что обсудить",
                "Ближайшее обслуживание",
                "@media print",
                "viewport",
            ):
                self.assertIn(name, html)
            for hidden in (
                "VIN",
                "settings",
                "config-examples",
                "<script",
                "http:",
                "https:",
            ):
                self.assertNotIn(hidden, html)
        for tech in ("43 01 03 01", "47 01 03 01", "test-engine", "Учебный стоп-кадр"):
            self.assertIn(tech, service)
            self.assertNotIn(tech, owner)

    def test_no_personal_or_untrusted_fields_in_output(self):
        raw = json.loads((EXAMPLES / "logan-broken.json").read_bytes())
        personal = "SECRET-VIN-ID-123"
        raw.update(vin=personal, comments=personal)
        raw["frames"][30]["readings"][0]["raw"] = "<script>" + personal + "</script>"
        path = self.folder / (personal + ".json")
        path.write_text(json.dumps(raw), encoding="utf-8")
        report = compare_sessions(sample("ok"), observe(read_trip(path)))
        for audience in ("owner", "service"):
            html = render_html(report, audience)
            self.assertNotIn(personal, html)
            self.assertNotIn(str(self.folder), html)
            self.assertNotIn("<script", html)
            self.assertIn("Ошибка формата", html)

    def test_invalid_export_and_overwrite_refused(self):
        report = compare_sessions(sample("ok"), sample("stored"))
        with self.assertRaises(ValueError):
            save_report(report, "other", self.path)
        with self.assertRaises(ValueError):
            save_report(report, "service", self.path.with_suffix(".json"))
        self.assertFalse(self.path.exists())
        self.path.write_bytes(b"old")
        self.assertEqual(cli(self.first, self.second, self.path)[0], 1)
        self.assertEqual(self.path.read_bytes(), b"old")

    def test_command_no_file_for_errors(self):
        corrupt = self.folder / "corrupt.json"
        doc = json.loads(self.second.read_bytes())
        doc["frames"][-1]["readings"][0]["value"] = -1
        corrupt.write_text(json.dumps(doc), encoding="utf-8")
        for second in (
            EXAMPLES / "kalina-pending.json",
            ROOT / "config-examples/logan-initial.json",
            corrupt,
            self.first,
        ):
            code, out, err = cli(self.first, second, self.path)
            self.assertEqual((code, out), (1, ""))
            self.assertTrue(err)
            self.assertFalse(self.path.exists())
        self.assertEqual(cli(self.first, self.second, self.path, "--at-b", "301")[0], 1)
        self.assertFalse(self.path.exists())

    def test_command_comparison_at_different_times(self):
        code, out, err = cli(
            self.first, self.first, self.path, "--at-a", "290", "--at-b", "300"
        )
        self.assertEqual((code, err), (0, ""))
        self.assertIn("сохранён", out)
        self.assertIn("-78 об/мин", self.path.read_text(encoding="utf-8"))

    def test_db_readonly_reminder_for_selected_profile_only(self):
        db = self.folder / "журнал с пробелами.sqlite3"
        self.assertEqual(cli(self.first, self.second, self.path, "--db", db)[0], 1)
        self.assertFalse(db.exists())
        with closing(Library(db)) as lib:
            lib.car("logan").add_work(Work(WORK_TYPES[0], "2025-11-10", 90000, 7500))
            lib.car("kalina").add_work(Work(WORK_TYPES[1], "2025-11-10", 30000, 2000))
        data = db.read_bytes()
        self.assertEqual(cli(self.first, self.second, self.path, "--db", db)[0], 0)
        self.assertEqual(db.read_bytes(), data)
        html = self.path.read_text(encoding="utf-8")
        self.assertIn("97 500 км", html)
        self.assertNotIn("32 000 км", html)


@unittest.skipIf(tk is None, "Нет Tkinter")
class ReportWindowTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "report.html"
        self.lib = Library(Path(temp.name) / "test.sqlite3")
        self.addCleanup(self.lib.close)
        self.app = GarageApp(self.root, self.lib)
        self.addCleanup(self.app.close)
        self.app.drive.go(290)
        self.app.drive.snapshot()
        self.app.navigate(5)
        self.root.update()
        self.ui = self.app.reports

    def choose(self, i):
        box = self.ui.selectors[1][0]
        box.current(i)
        box.event_generate("<<ComboboxSelected>>")
        self.root.update()

    def test_select_swap_export(self):
        self.assertIsNone(self.ui.report)
        self.choose(2)
        self.assertEqual(self.ui.report.changes[0].kind, "new")
        self.ui.swap_button.invoke()
        self.assertEqual(self.ui.report.changes[0].kind, "not_observed")
        self.ui.buttons["service"].invoke()
        with patch(
            "garage.report_ui.filedialog.asksaveasfilename", return_value=str(self.path)
        ):
            self.ui.save.invoke()
        self.assertIn("43 01 03 01", self.path.read_text(encoding="utf-8"))
        self.assertEqual(self.app.seconds, 290)

    def test_snapshot_identity_and_profile_switch(self):
        self.choose(len(self.ui.options) - 1)
        self.assertIsNone(self.ui.report)
        self.assertEqual(self.ui.save["state"], "disabled")
        time = self.ui.selectors[1][1]
        time.current(30)
        time.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertTrue(self.ui.report.same_trip)
        self.app.switch("kalina")
        self.assertIsNone(self.app.reports.report)
        self.assertEqual(len(self.app.reports.options), 7)
