"""Проверки окон Qt. Реальный драйвер подменяется до создания окна."""

import os
import sys
import time
import unittest
from unittest.mock import patch
from threading import Event

from garage.desktop import load_runtime
from garage.library import Library, ROOT
from garage.inspection import saved_review
from garage.source import load_recording
from garage.usb import BAUDS, CloseError, UsbError
from garage.workshop import segments, series

if not load_runtime():
    raise RuntimeError("Установите зависимости из requirements-qt.txt")
if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtTest import QTest
import pyqtgraph as pg
from garage_qt.main import Window, PAGES
from garage_qt.design import THEMES as ACTIVE_THEMES, Theme, TOKENS
from garage_qt.inspection import Review
from garage_qt.plots import Chart, interpolate, scale
from garage_qt.preflight import summary

sys.path.insert(0, str(ROOT / "tests"))
import test_engine as previous
import test_basic

# Прежние палитры оставлены только для проверки перерисовки виджетов.
THEMES = (
    *ACTIVE_THEMES,
    Theme("Дневная", **TOKENS["themes"]["day"]),
    Theme("Ночная трасса", **TOKENS["themes"]["night"]),
)

APP = W.QApplication.instance() or W.QApplication([])
APP.setStyle("Fusion")
pg.setConfigOptions(antialias=True, useOpenGL=False)


def flush():
    APP.processEvents()
    C.QCoreApplication.sendPostedEvents(None, C.QEvent.DeferredDelete)
    APP.processEvents()


class Curves(unittest.TestCase):
    def test_exact_samples_monotone_no_overshoot(self):
        files = list((ROOT / "examples").glob("*.json"))
        self.assertEqual(len(files), 14)
        for file in files:
            recording = load_recording(file)
            for i in range(3):
                for part in segments(series(recording, i)):
                    x, y = interpolate(part)
                    xs, ys = interpolate(part, False)
                    self.assertEqual([x[0], x[-1]], [xs[0], xs[-1]])
                    self.assertEqual([y[x.index(t)] for t in xs], ys)
                    for a, b in zip(xs, xs[1:]):
                        vals = y[x.index(a) : x.index(b) + 1]
                        self.assertEqual(vals, sorted(vals, reverse=vals[0] > vals[-1]))

    def test_ticks_negative_positive_constant_and_missing(self):
        for values in ((0,), (-40, -20), (-20, 110), (1500.25,), (None,)):
            ticks = scale(values)
            self.assertIn(0, ticks)
            self.assertLess(ticks[0], ticks[-1])
            for v in values:
                if v is not None:
                    self.assertTrue(ticks[0] <= v <= ticks[-1])

    def test_gaps_and_single_points(self):
        values = [-20, -10, None, 10, None, None, 30, 31] + [None] * 53
        c = Chart(THEMES[0], values, 1)
        self.addCleanup(c.deleteLater)
        self.assertEqual(
            [list(item.xData) for item in c.parts if isinstance(item, pg.PlotDataItem)],
            [[0, 10], [60, 70]],
        )
        c.select(20)
        self.assertEqual(len(c.marker.points()), 0)
        c.select(30)
        self.assertEqual(len(c.marker.points()), 1)
        c.draw_series(False)
        self.assertEqual(len(c.parts), 5)
        empty = Chart(THEMES[0], [None] * 61, 2)
        self.addCleanup(empty.deleteLater)
        empty.zoom(0.2, 0)
        self.assertEqual(empty.empty.pos().x(), 60)


class Desktop(previous.Base):
    def setUp(self):
        super().setUp()
        self.errors = []
        self.enterContext(
            patch.object(
                sys, "excepthook", lambda kind, exc, tb: self.errors.append(exc)
            )
        )
        self.db = Library(self.dir / "training.sqlite3")
        self.addCleanup(self.db.close)
        self.ini = self.dir / "display.ini"
        self.w = Window(self.db, self.ini)
        self.w.set_mode(True)
        self.w.setAttribute(C.Qt.WA_DontShowOnScreen)
        self.w.resize(1280, 820)
        self.w.show()
        flush()
        self.addCleanup(self.finish)

    def finish(self):
        self.w.close()
        self.w.deleteLater()
        flush()
        self.assertFalse(self.errors, self.errors)

    def test_pages_themes_and_local_examples(self):
        w = self.w
        self.assertEqual(len(ACTIVE_THEMES), 1)
        self.assertEqual(len(THEMES), 3)
        self.assertEqual(len(PAGES), 9)
        w.navigate("history")
        for key in ("logan", "kalina"):
            w.switch(key)
            w.active.example()
            result = w.active.result.toPlainText()
            for word in ("УЧЕБНЫЕ", "1500", "P0301"):
                self.assertIn(word, result)
            self.assertFalse(w.active.save.isEnabled())
        self.assertIn("Порты не запрашивались", summary())
        for theme in THEMES:
            w.change_theme(theme)
            for index in PAGES:
                w.tabs[index].click()
                flush()
                self.assertEqual(w.page, index)
                self.assertFalse(w.grab().isNull())
                if sys.platform == "win32":
                    self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0)
                    if index not in ("home", "diag", "tune"):
                        self.assertEqual(
                            w.scroll.verticalScrollBar().maximum(), 0, index
                        )
        w.library("monitor")
        w.active.smoothing.setChecked(False)
        w.settings.sync()
        reopened = Window(self.db, self.ini)
        self.assertFalse(reopened.smooth)
        self.assertEqual(reopened.theme, THEMES[0])
        reopened.deleteLater()
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_playback_all_frames_and_failures(self):
        w = self.w
        w.library("diag")
        for key in ("logan", "kalina"):
            w.switch(key)
            for item in w.car.trips():
                w.choose(item["id"])
                page = w.active
                for n in range(61):
                    page.seek(n * 10)
                    self.assertEqual(page.slider.value(), n)
                    self.assertEqual([p.selected for p in page.plots], [n * 10] * 3)
                    self.assertEqual(page.readings.rowCount(), 6)
                page.seek(300)
                expected = {
                    "ok": "Кодов двигателя нет",
                    "pending": "P0301",
                    "stored": "Стоп-кадр",
                    "nodata": "Нет данных",
                    "timeout": "Обрыв связи",
                    "broken": "Ошибка формата",
                    "unsupported": "Не поддерживается",
                }
                self.assertIn(expected[item["scenario"]], page.summary.text())
                flush()
        self.load.assert_not_called()

    def test_compact_size_and_gap_after_loss(self):
        w = self.w
        w.resize(960, 600)
        for i in PAGES:
            w.navigate(i)
            flush()
            if sys.platform == "win32":
                self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0, i)
        w.library("monitor")
        w.choose(next(t["id"] for t in w.car.trips() if t["scenario"] == "timeout"))
        page = w.active
        self.assertEqual(page.chart.gaps[300], "Обрыв связи")
        self.assertEqual(page.chart.parts[0].xData[-1], 290)
        self.assertEqual(page.current.text(), "Обрыв связи")
        self.assertEqual(len(page.chart.marker.points()), 0)
        page.seek(290)
        self.assertIn("1 578", page.current.text())
        self.assertEqual(len(page.chart.marker.points()), 1)
        self.load.assert_not_called()

    def test_desktop_dispatch(self):
        from garage.desktop import run

        path = self.dir / "alternative.sqlite3"
        with patch("garage_qt.main.run", return_value=0) as modern:
            self.assertEqual(run(path, inspections=True), 0)
            modern.assert_called_once_with(path, inspections=True)
        # Эмуляция прежнего окна без второго графического цикла.
        with patch("garage.app.run", return_value=0) as classic:
            self.assertEqual(run(path, classic=True), 0)
            with patch("garage.desktop.load_runtime", return_value=False):
                self.assertEqual(run(path), 0)
            self.assertEqual(classic.call_count, 2)
        self.load.assert_not_called()

    def test_axes_hover_click_zoom_and_timer(self):
        w = self.w
        w.library("diag")
        flush()
        self.assertEqual([v.text() for v in w.active.values], ["1 500", "76", "45"])
        w.active.plots[0].seek.emit(300)
        flush()
        page = w.active
        self.assertIn("1 500 об/мин", page.current.text())
        c = page.chart
        self.assertTrue(c.renderHints() & G.QPainter.Antialiasing)
        self.assertIn("мин:сек", c.getAxis("bottom").labelText)
        self.assertIn("об/мин", c.getAxis("left").labelText)
        self.assertIn(0, c.ticks)
        self.assertGreater(len(c.parts[0].xData), 61)
        page.smoothing.click()
        self.assertEqual(len(c.parts[0].xData), 61)
        point = c.mapFromScene(c.vb.mapViewToScene(C.QPointF(330, 1500)))
        self.assertEqual(c.nearest(C.QPointF(point)), 330)
        event = G.QMouseEvent(
            C.QEvent.MouseMove,
            C.QPointF(point),
            C.QPointF(point),
            C.Qt.NoButton,
            C.Qt.NoButton,
            C.Qt.NoModifier,
        )
        APP.sendEvent(c.viewport(), event)
        self.assertTrue(c.hint.isVisible())
        self.assertIn("05:30", c.hint.toPlainText())
        QTest.mouseClick(c.viewport(), C.Qt.LeftButton, pos=point)
        self.assertEqual(w.seconds, 330)
        c.zoom(0.5)
        self.assertEqual(c.end - c.begin, 300)
        page.slider.setValue(59)
        page.play.click()
        page.tick()
        self.assertEqual(w.seconds, 600)
        self.assertFalse(page.timer.isActive())
        page.play.click()
        self.assertEqual(w.seconds, 0)
        w.switch("kalina")
        self.assertFalse(page.timer.isActive())
        for i, unit in enumerate(("об/мин", "°C", "км/ч")):
            w.active.choose_metric(i)
            self.assertIn(unit, w.active.chart.getAxis("left").labelText)

    def test_import_snapshot_export_and_virtual(self):
        w = self.w
        w.library("diag")
        with patch.object(
            W.QFileDialog,
            "getOpenFileName",
            return_value=(str(ROOT / "examples/logan-ok.json"), ""),
        ):
            w.active.import_trip()
        w.active.seek(250)
        w.active.snapshot()
        self.assertEqual(w.car.snapshots()[0]["seconds"], 250)
        for kind in ("json", "csv"):
            target = self.dir / ("out." + kind)
            with patch.object(
                W.QFileDialog, "getSaveFileName", return_value=(str(target), "")
            ):
                w.active.export(kind)
            self.assertGreater(target.stat().st_size, 100)
        self.assertEqual(load_recording(self.dir / "out.json").selected_s, 250)
        with patch("garage_qt.drive.details") as display:
            w.active.virtual()
            self.assertIn("010C", display.call_args.args[-1])
        w.switch("kalina")
        self.assertFalse(w.car.snapshots())
        w.switch("logan")
        self.assertEqual(w.seconds, 250)
        self.load.assert_not_called()

    def test_service_configuration_and_copies(self):
        w = self.w
        w.library("care")
        w.active.km.setText("25000")
        w.active.interval.setText("5000")
        w.active.submit()
        self.assertIn(30000, w.car.reminders().values())
        w.active.rows.selectRow(0)
        with patch("garage_qt.pages.confirm", return_value=True):
            w.active.remove()
            self.assertFalse(w.car.works())
            w.library("tune")
            before = w.car.config()
            w.active.backup()
            ctrl = next(iter(w.active.controls.values()))
            ctrl.setCurrentIndex(1 if ctrl.currentIndex() == 0 else 0)
            changed = w.active.target
            self.assertNotEqual(before, changed)
            w.switch("kalina")
            self.assertNotIn("kalina", w.drafts)
            w.switch("logan")
            self.assertEqual(w.active.target, changed)
            w.active.apply(changed, "Применено")
            self.assertEqual(w.car.config(), changed)
            w.active.restore()
            self.assertEqual(w.car.config(), before)
            with patch("garage_qt.pages.details") as history:
                w.active.history()
                history.assert_called_once()
        self.load.assert_not_called()

    def test_reports(self):
        self.w.library("reports")
        page = self.w.active
        page.selectors[1][0].setCurrentIndex(2)
        page.select(1)
        self.assertIn("P0301", page.preview.toPlainText())
        for i in range(2):
            page.audience.setCurrentIndex(i)
            page.refresh()
            target = self.dir / f"{i}.html"
            with patch.object(
                W.QFileDialog, "getSaveFileName", return_value=(str(target), "")
            ):
                page.export()
            self.assertIn("P0301", target.read_text(encoding="utf-8"))
            page.swap()
        self.assertNotEqual(
            (self.dir / "0.html").read_bytes(), (self.dir / "1.html").read_bytes()
        )

    def wait_ready(self):
        deadline = time.monotonic() + 5
        while self.dlg.busy and time.monotonic() < deadline:
            QTest.qWait(15)
        self.assertFalse(self.dlg.busy)

    def simulate(self):
        self.w.open_usb()
        self.dlg = d = self.w.adapter
        self.load.assert_not_called()
        d.scan()
        self.wait_ready()
        self.assertEqual(d.port.currentIndex(), 0)
        self.assertEqual(d.baud.currentIndex(), -1)
        self.assertEqual(d.profile.currentIndex(), -1)
        self.assertFalse(self.dev.opened)
        d.port.setCurrentIndex(0)
        d.baud.setCurrentIndex(BAUDS.index(38400))
        return d

    def test_separate_permissions_and_identity(self):
        d = self.simulate()
        with patch("garage_qt.adapter.confirm", return_value=False):
            d.probe()
            self.assertFalse(self.dev.opened)
        with patch("garage_qt.adapter.confirm", return_value=True):
            d.probe()
            self.wait_ready()
            self.assertEqual(self.dev.sent, ["ATI"])
            d.profile.setCurrentIndex(0)
            self.assertTrue(d.basic.isEnabled())
            d.baud.setCurrentIndex(0)
            self.assertIsNone(d.verified)
            d.poll()
            self.assertEqual(self.dev.sent, ["ATI"])
            d.baud.setCurrentIndex(BAUDS.index(38400))
            d.probe()
            self.wait_ready()
        with patch("garage_qt.adapter.confirm", return_value=False):
            d.poll(basic=True)
            self.assertEqual(self.dev.sent, ["ATI", "ATI"])
        with patch("garage_qt.adapter.confirm", return_value=True):
            d.poll()
            d.poll(basic=True)
            self.wait_ready()
            self.assertIsNone(self.w.adapter)
            self.assertIsNone(d.verified)
            self.assertEqual(self.dev.sent, ["ATI", "ATI", *previous.SINGLE])
            self.assertEqual(self.dev.closed, 3)

    def test_simulated_usb_review_and_export(self):
        test_basic.responses(self.dev)
        d = self.simulate()
        with patch("garage_qt.adapter.confirm", return_value=True):
            d.probe()
            self.wait_ready()
            d.profile.setCurrentIndex(0)
            d.poll(basic=True)
            self.wait_ready()
        self.assertIn("P0301", self.sessions()[0]["summary"])
        self.assertEqual(self.dev.closed, 2)
        self.assertFalse(self.dev.is_open)
        self.assertIsNone(self.w.adapter)
        self.w.navigate("history")
        page = self.w.active
        self.assertTrue(page.verify.isEnabled())
        review = Review(page, page.selected)
        self.assertEqual(review.address.currentIndex(), -1)
        review.address.setCurrentText("7E8")
        review.pid.setCurrentIndex(review.pid.findData("010C"))
        review.instrument.setText("Модель")
        review.reference.setText("1500")
        review.tolerance.setText("0")
        for q, value in {"03": "P0301", "07": "P0133", "0A": "нет"}.items():
            review.codes[q].setText(value)
        with self.assertRaises(UsbError):
            review.save()
        review.checked.setChecked(True)
        review.save()
        self.assertEqual(saved_review(page.selected)["address"], "7E8")
        with patch.object(
            W.QFileDialog, "getExistingDirectory", return_value=str(self.dir)
        ):
            page.export()
        self.assertIn("Проверено по эталону", page.cards["logan"].text())
        self.assertEqual(len(list(self.dir.glob("Garage-*/record.json"))), 1)
        self.w.switch("kalina")
        self.assertIsNone(self.w.active.selected)

    def test_cancel_during_close_and_driver_error(self):
        d = self.simulate()
        entered = Event()

        def fake(*args, **kwargs):
            entered.set()
            kwargs["cancel"].wait(2)
            raise CloseError("Не удалось закрыть")

        with (
            patch("garage_qt.adapter.check_adapter", side_effect=fake),
            patch("garage_qt.adapter.confirm", return_value=True),
            patch.object(W.QMessageBox, "warning") as warn,
        ):
            d.probe()
            self.assertTrue(entered.wait(2))
            d.reject()
            self.wait_ready()
            warn.assert_called_once()
            self.assertIsNone(d.verified)
            self.assertFalse(self.dev.opened)


if __name__ == "__main__":
    unittest.main()
