"""Проверки 4.7–5.5. Вызов только через qa.offline."""

from dataclasses import replace
import json
import os
from types import SimpleNamespace
from unittest.mock import patch, Mock
from unittest import TestCase

from qa.first_tests import WizardCase, texts
from qa.qt_tests import C, W, ROOT, flush, BAUDS
from garage import catalog, history, experience, review, review_demo, review_store
from garage.service import Book, Job
from garage.results import Field
from garage.usb import UsbError
from garage_qt import dashboard, telemetry
from garage_qt.review import ReviewDialog


def readings():
    item = review_demo.sample("cold")
    rows = []
    for i, rpm in enumerate((790, 830, 800, 860, 810, 820, 1510), 1):
        block = replace(
            item.result.blocks[0],
            fields={
                "010C": Field("ok", rpm, "об/мин"),
                "010D": Field("ok", 0, "км/ч"),
                "0105": Field("timeout"),
            },
        )
        rows.append(
            replace(
                item,
                session_id=i,
                started=f"2026-03-{i:02}T08:30:00",
                versions=(("7E8", "D1"),),
                result=replace(item.result, blocks=(block,)),
            )
        )
    return rows


class Logic(TestCase):
    def test_51(self):
        rows = readings()
        c = review.Context(phase="warm", mode="idle")
        contexts = {r.session_id: c for r in rows}

        def result():
            return "\n".join(experience.typical(rows[-1], c, rows, contexts, "7E8"))

        self.assertIn("медиана 815", result())
        self.assertIn("медиана 0", result())
        self.assertIn("пропусков 6", result())
        self.assertIn("за пределами", result())
        self.assertNotIn("норм", result())
        rows[0] = replace(rows[0], vehicle_id="other")
        self.assertIn("медиана 820", result())
        rows[1] = replace(rows[1], origin="journal", source="usb")
        self.assertNotIn("медиана", result())
        rows[:] = readings()
        rows[4] = replace(rows[4], versions=(("7E8", "D2"),))
        self.assertIn("Сопоставимых проверок · 1", result())
        rows[:] = readings()
        contexts[6] = replace(c, phase="cold")
        self.assertIn("Сопоставимых проверок · 0", result())
        self.assertNotIn(
            "медиана", str(experience.typical(rows[-1], c, rows, contexts, "7E9"))
        )

    def test_53_54(self):
        pkg = catalog.parse(catalog.bundled())
        for name in ("logan", "old", "can"):
            with self.subTest(name=name):
                u = catalog.examples()[name]
                self.assertEqual(
                    catalog.cards(pkg, u)[0].availability, "Можно проверить"
                )
                self.assertEqual(
                    catalog.cards(pkg, replace(u, equipment=()))[0].availability,
                    "Есть описание",
                )
                link = catalog.Link(buses=("K-Line",) if u.bus == "CAN" else ("CAN",))
                self.assertEqual(
                    catalog.cards(pkg, u, link)[0].availability,
                    "Нужен другой интерфейс",
                )
                model = catalog.read_model(
                    pkg, u, catalog.Link(), True, lambda: u, lambda key: False
                )
                self.assertEqual(
                    catalog.cards(pkg, u, snapshot=model)[0].availability, "Прочитано"
                )
                for bad in (
                    replace(u, hardware="?"),
                    replace(u, software="?"),
                    replace(u, family=""),
                    replace(u, bus="?"),
                    replace(u, protocol="?"),
                    replace(u, source="usb"),
                ):
                    read = Mock()
                    self.assertEqual(
                        catalog.cards(pkg, bad, snapshot=model)[0].availability,
                        "Неизвестно",
                    )
                    self.assertRaises(
                        UsbError,
                        catalog.read_model,
                        pkg,
                        bad,
                        catalog.Link(),
                        True,
                        lambda: bad,
                        read,
                    )
                    self.assertRaises(
                        UsbError,
                        catalog.read_model,
                        pkg,
                        u,
                        catalog.Link(),
                        True,
                        lambda: bad,
                        read,
                    )
                    read.assert_not_called()


class Screens(WizardCase):
    def capture(self, key, obj):
        if os.getenv("GARAGE_SHOTS") == "5.5":
            flush()
            self.assertTrue(obj.grab().save(str(ROOT / "qa" / ("5.5-" + key + ".png"))))

    def test_47(self):
        self.w.set_mode(False)
        self.w.set_private(False)
        p = self.driver.ports.return_value[0]
        p.serial_number = "DEVICE-1"
        d = self.probe()
        sent = list(self.dev.sent)
        d.scan()
        self.wait(lambda: not d.busy)
        self.assertFalse(d.verified)
        self.assertEqual(d.baud.currentIndex(), BAUDS.index(38400))
        self.assertEqual(self.dev.sent, sent)
        p.serial_number = "DEVICE-2"
        d.probe()
        self.wait(lambda: not d.busy)
        self.assertFalse(d.verified)
        self.assertEqual(self.dev.sent, sent)
        d.scan()
        self.wait(lambda: not d.busy)
        self.assertIsNone(d.selection())
        p.serial_number = "DEVICE-1"
        self.driver.ports.return_value.append(
            SimpleNamespace(
                device="COM99", vid=p.vid, pid=p.pid, serial_number=p.serial_number
            )
        )
        d.scan()
        self.wait(lambda: not d.busy)
        d.port.setCurrentIndex(0)
        self.assertEqual(d.baud.currentIndex(), -1)
        self.driver.ports.return_value.pop()
        d.scan()
        self.wait(lambda: not d.busy)
        with patch.object(self.dev, "open", side_effect=PermissionError):
            d.probe()
            self.wait(lambda: not d.busy)
        self.assertFalse(d.verified)
        d.retry.click()
        self.wait(lambda: not d.busy)
        self.assertTrue(d.verified)
        self.assertEqual(self.dev.sent, ["ATI", "ATI"])
        d.reject()
        self.assertFalse(self.log.exists())

    def test_48_live_stop(self):
        self.dev.responses["0100"] = b"7E8 06 41 00 08 10 00 00"
        d = self.probe()
        d.capture.click()
        panel = d.live_panel
        self.wait(lambda: len(panel.points) >= 3)
        d.bookmark.click()
        self.wait(lambda: panel.marks)
        self.assertTrue(d.stop_button.isVisible() and d.stop_button.isEnabled())
        self.capture("live", d)
        d.stop_button.click()
        sent = list(self.dev.sent)
        self.wait(lambda: not d.busy)
        self.settle()
        data = json.loads(self.sessions()[-1]["details"])
        self.assertEqual(list(panel.points), data["trace"])
        self.assertEqual(list(panel.marks), data["marks"])
        self.assertEqual(self.dev.sent, sent)
        self.assertEqual(sum(q in ("010C", "0105") for q in sent), len(panel.points))
        self.assertFalse(self.dev.is_open)

    def test_48_slow(self):
        panel = dashboard.Panel(self.w, live=True)
        self.addCleanup(panel.deleteLater)
        pts = [
            dict(t=0, pid=12, values={"7E8": 800, "7E9": 1000}),
            dict(t=0.9, pid=13, values={"7E8": 0}),
            dict(t=2, pid=12, values={"7E8": None, "7E9": 1400}),
        ]
        panel.update_points(pts, [1.5], 2.1)
        self.assertIn("Пропуск", panel.gauges[0].value.text())
        self.assertIn("0 км/ч", panel.gauges[1].value.text())
        panel.block.setCurrentIndex(1)
        self.assertIn("1400", panel.gauges[0].value.text())
        self.assertTrue(panel.gauges[1].isHidden())
        panel.update_points(pts, [1.5], 8)
        self.assertIn("Нет свежего", panel.gauges[0].value.text())
        panel.update_points([], [])
        self.assertTrue(panel.gauges[0].isHidden())
        self.assertFalse(self.dev.sent)

    def test_49(self):
        w = self.w
        w.resize(1366, 920)
        doc = telemetry.example()
        telemetry.view(w, doc, "Учебные данные · два датчика, пропуски и метка")
        graph = w.sheet
        graph.findChild(W.QAbstractButton, "panel").click()
        self.settle()
        panel = w.sheet.findChild(dashboard.Panel)
        self.capture("dashboard", w.sheet)
        panel.edit.click()
        for i in (0, 1):
            panel.sensors.item(i).setCheckState(C.Qt.Checked)
        panel.sensors.setCurrentRow(0)
        panel.move_item(1)
        self.assertEqual(dashboard.favourites(w.settings), (5, 12))
        self.assertIn("нет данных", panel.gauges[0].value.text())
        w.settings.sync()
        w.sheet.reject()
        self.settle()
        self.assertIs(w.sheet, graph)
        graph.reject()
        self.settle()
        other = self.open()
        restored = dashboard.Panel(other)
        self.addCleanup(restored.deleteLater)
        self.assertEqual(restored.preset.currentText(), "Избранное")
        restored.update_points([dict(t=1, pid=5, values={"7E9": 32})], [])
        self.assertIn("32 °C", restored.gauges[0].value.text())
        self.assertIn("нет данных", restored.gauges[1].value.text())
        restored.reset()
        self.assertFalse(dashboard.favourites(other.settings))
        self.assertFalse(self.dev.sent)

    def test_51(self):
        rows = readings()
        c = review.Context(phase="warm", mode="idle")
        self.w.demo_reviews.update({r.session_id: c for r in rows})
        d = ReviewDialog(self.w, rows[-1], rows, None, c)
        d.personal()
        self.settle()
        self.assertIn("медиана 815", texts(self.w.sheet))
        self.capture("history", self.w.sheet)
        self.w.sheet.reject()
        self.settle()
        self.assertIs(self.w.sheet, d)
        d.reject()

    def test_52(self):
        first = self.poll()
        # Отдельная временная машина, ни один из двух сеансов не учебный пример интерфейса.
        key = history.save_card(name="Проверка 52")
        history.bind(first.session_id, key)
        second = self.poll()
        history.bind(second.session_id, key)
        rows = history.catalog()[1]
        b, a = rows
        self.assertTrue(review.eligible(a, b))
        book = Book()
        job = Job("Осмотр на модели", b.started[:10], 100, "ТО", 0)
        book.save(key, job)
        event = next(iter(book.entries(key)))
        c = review.Context(
            "repair",
            "cold",
            "idle",
            "idle",
            "После запуска",
            a.session_id,
            "cold",
            "idle",
            event,
            event_stamp=review.event_stamp(job),
        )
        review_store.save(b, c)
        d = ReviewDialog(self.w, b, rows, book, c)
        d.personal()
        self.settle()
        child = self.w.sheet
        child.tab.setCurrentIndex(1)
        child.search.setText("P0301")
        self.assertIsNotNone(child.selected)
        self.assertFalse(child.selected.complete)
        child.finding.setText("Учебный осмотр")
        child.outcome.setText("Учебный повтор")
        child.save.click()
        self.assertIn("сохранён", child.feedback.text())
        child.state.setCurrentIndex(1)
        self.assertTrue(child.selected.complete)
        self.capture("case", child)
        child.before.click()
        self.settle()
        self.assertIn("P0301", texts(self.w.sheet))
        self.w.sheet.reject()
        self.settle()
        child.search.setText("чужой случай")
        self.assertIsNone(child.selected)
        child.reject()
        self.settle()
        d.reject()
        ctx, notes = experience.load_for(b)
        saved = experience.cases(b, rows, ctx, book.entries(key), notes)[0]
        self.assertTrue(saved.complete)
        self.assertEqual(saved.finding, "Учебный осмотр")
        from garage import diagnostic_log, log_schema

        output = diagnostic_log.render([diagnostic_log.load(b)]).text
        self.assertIn("P0301", output)
        self.assertNotIn(saved.finding, output)
        self.assertNotIn(saved.outcome, output)
        restored = self.dir / "restored55.sqlite3"
        log_schema.recover(self.log, restored)
        with patch("garage.engine_log.DATABASE", restored):
            self.assertEqual(experience.load_for(b), (ctx, notes))
            self.assertEqual(
                diagnostic_log.render([diagnostic_log.load(b)]).text, output
            )
        self.assertFalse(
            experience.cases(b, rows, ctx, {event: replace(job, name="Другая")}, notes)[
                0
            ].complete
        )
        self.assertFalse(
            experience.cases(
                replace(b, vehicle_id=key + 1), rows, ctx, book.entries(key), notes
            )
        )

    def test_55(self):
        self.w.navigate("settings")
        self.settle()
        self.click("phonePreview")
        p = self.w.sheet
        self.assertFalse(p.deadline)
        self.assertFalse(p.device.isVisible())
        p.start.click()
        for _ in range(3):
            p.pin.setText("wrong")
            p.unlock()
        self.assertFalse(p.deadline)
        p.start.click()
        p.pin.setText(p.code)
        p.unlock()
        self.assertFalse(p.code)
        self.assertIn("7E9", p.title.text())
        self.capture("phone", p)
        p.choose.setCurrentIndex(2)
        self.assertIn("P0301", texts(p))
        p.end.click()
        self.assertFalse(p.title.text() or p.result.text() or p.timer.isActive())
        p.start.click()
        p.deadline = 1
        with patch("garage_qt.phone.monotonic", return_value=2):
            p.tick()
        self.assertIn("истекло", p.countdown.text())
        self.assertFalse(self.dev.sent or self.log.exists())
        p.reject()
