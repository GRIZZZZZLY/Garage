"""Проверка двух источников, переходов, размеров окна и доступности без периферии."""

import sqlite3
import sys
import unittest
from contextlib import closing
from unittest.mock import patch

from qa.offline import install, forbidden
from qa.qt_tests import APP, C, G, W, ROOT, THEMES, Window, Library, QTest, flush
from garage_qt.design import ICONS, glyph, font
from garage_qt.overview_data import scenario
from garage_qt.shell import PAGES
from garage_qt.vehicle import draw_vehicle
from qa.overview_views import SIZES
from test_inspection import Base


def setUpModule():
    install()


class Safety(unittest.TestCase):
    def test_isolation(self):
        # Аудит вызываем явно, без попыток обратиться к сети, порту или рабочему файлу.
        self.assertTrue(sys._garage_offline)
        for event, args in (
            ("socket.connect", (None, None)),
            ("socket.getaddrinfo", ("localhost",)),
            ("sqlite3.connect", (str(ROOT / "data" / "garage.sqlite3"),)),
            (
                "sqlite3.connect",
                ((ROOT / "data" / "engine.sqlite3").as_uri() + "?mode=ro",),
            ),
        ):
            with self.assertRaises(AssertionError):
                sys.audit(event, *args)
        try:
            import serial
            from serial.tools import list_ports
        except ModuleNotFoundError:
            self.assertIsNone(__import__("importlib").util.find_spec("serial"))
        else:
            self.assertIs(serial.Serial.open, forbidden)
            self.assertIs(list_ports.comports, forbidden)
            with self.assertRaises(AssertionError):
                forbidden()


class WindowCase(Base):
    def setUp(self):
        super().setUp()
        self.errors = []
        self.enterContext(
            patch.object(
                sys, "excepthook", lambda kind, exc, tb: self.errors.append(exc)
            )
        )
        self.lib = self.enterContext(closing(Library(self.dir / "training.sqlite3")))
        self.ini = self.dir / "display.ini"
        self.w = self.open()
        self.w.resize(1366, 768)
        flush()

    def open(self):
        w = Window(self.lib, self.ini)
        w.set_mode(True)
        w.setAttribute(C.Qt.WA_DontShowOnScreen)
        w.show()
        w.activateWindow()
        flush()
        self.addCleanup(self.finish, w)
        return w

    def finish(self, w):
        if w.sheet:
            w.sheet.reject()
        w.close()
        w.deleteLater()
        flush()
        self.assertFalse(self.errors, self.errors)

    def click(self, key):
        w = self.w
        if w.sheet:
            item = w.sheet.actions[key]
        else:
            item = next(
                b for b in w.findChildren(W.QAbstractButton, key) if b.isVisible()
            )
            if w.scroll.isAncestorOf(item):
                w.scroll.ensureWidgetVisible(item)
                flush()
        QTest.mouseClick(item, C.Qt.LeftButton)
        flush()
        self.assertFalse(self.errors, self.errors)


class OverviewTests(WindowCase):
    def test_clean_and_usb_route(self):
        self.assertEqual(self.w.page, "home")
        self.assertIsNone(self.w.demo)
        self.assertIsNone(self.w.last)
        self.click("primary")
        self.assertFalse(self.w.in_demo)
        d = self.w.adapter
        self.assertEqual(
            [x.currentIndex() for x in (d.profile, d.port, d.baud)], [-1, -1, -1]
        )
        d.reject()
        flush()
        self.assertFalse(self.log.exists())
        self.load.assert_not_called()

    def test_demo_codes_and_frame(self):
        self.click("demo")
        d = self.w.demo
        self.assertEqual(d.readings, (1500, 76, 0, 14.2))
        self.assertEqual([d.sample(300, i) for i in range(4)], list(d.readings))
        self.assertEqual((d.profile, d.source, d.due - d.km), ("logan", "fixture", 780))
        self.click("issue:P0301")
        self.assertIn("2 000 об/мин · 90 °C · 45 км/ч", self.w.sheet.body.text())
        QTest.keyClick(self.w.sheet, C.Qt.Key_Escape)
        flush()
        self.assertIsNone(self.w.sheet)
        self.click("issue:P0133")
        self.assertNotIn("2 000", self.w.sheet.body.text())
        self.click("diag")
        self.assertEqual(self.w.page, "diag")
        self.w.open_usb()
        self.assertIsNone(self.w.adapter)
        self.load.assert_not_called()

    def test_metrics_and_service(self):
        self.click("demo")
        for i in range(4):
            self.click("metric:" + str(i) if i else "firstMetric")
            self.assertEqual(self.w.page, "monitor")
            self.assertEqual(self.w.active.chart.metric_index, i)
            self.assertEqual(self.w.active.chart.values[30], self.w.demo.readings[i])
            self.click("nav:home")
        self.click("job")
        self.assertIn("780 км", self.w.sheet.body.text())
        self.click("care")
        self.assertEqual(self.w.page, "care")
        self.click("nav:home")
        self.click("report")
        self.assertEqual(self.w.page, "reports")
        self.load.assert_not_called()

    def test_demo_return_and_archive(self):
        self.w.switch("kalina")
        previous = self.w.car.position()
        self.click("demo")
        self.click("nav:history")
        QTest.mouseClick(self.w.active.findChildren(W.QPushButton)[0], C.Qt.LeftButton)
        flush()
        self.assertTrue(self.w.archive)
        self.click("returnLive")
        self.assertFalse(self.w.archive)
        self.click("demo")
        self.click("case:ok")
        self.assertEqual(self.w.demo.readings, (832, 89, 0, 13.8))
        self.assertFalse(self.w.demo.issues)
        self.assertEqual(self.w.demo.protocol, "K-Line")
        self.click("demo")
        self.click("exit")
        self.assertIsNone(self.w.demo)
        self.assertEqual(self.w.car.profile, "kalina")
        self.assertEqual(previous, self.w.car.position())
        self.assertFalse(self.log.exists())
        self.load.assert_not_called()

    def test_open_precise_session_after_restart(self):
        self.scan("logan")
        target = self.scan("kalina")
        self.w.close()
        self.w = self.open()
        self.wait_for_log()
        self.assertEqual(self.w.last.session, target["id"])
        self.assertEqual(self.w.last.profile, "kalina")
        self.assertTrue(self.w.last.stamp)
        self.scan("kalina")
        self.load.reset_mock()
        self.click("last")
        self.assertTrue(C.QThreadPool.globalInstance().waitForDone(3000))
        flush()
        self.assertEqual(self.w.page, "diag")
        self.assertEqual(self.w.active.session_id, target["id"])
        self.click("demo")
        self.click("demo")
        self.click("exit")
        self.assertEqual(self.w.active.session_id, target["id"])
        self.load.assert_not_called()

    def wait_for_log(self):
        for _ in range(100):
            if not self.w.loading:
                return
            QTest.qWait(20)
        self.fail("История не загружена")

    def test_closed_screen_ignores_old_result(self):
        generation = self.w.generation
        self.click("demo")
        self.w.received(generation, None, "Ошибка старого экрана")
        self.assertEqual(self.w.demo.profile, "logan")
        self.assertFalse(self.w.log_error)
        self.load.assert_not_called()

    def test_invalid_log(self):
        self.log.write_bytes(b"not sqlite" * 80)
        self.w.navigate("home")
        self.wait_for_log()
        self.assertTrue(self.w.log_error)
        self.assertIsNone(self.w.last)
        self.assertEqual(self.log.read_bytes(), b"not sqlite" * 80)
        self.load.assert_not_called()

    def test_themes_geometry_and_edits(self):
        self.w.resize(1093, 614)
        self.w.library("care")
        self.w.active.km.setText("84620")
        self.assertIsNone(self.w.findChild(W.QAbstractButton, "themeQuick"))
        self.w.change_theme(THEMES[1])
        self.assertEqual(self.w.active.km.text(), "84620")
        self.assertEqual(self.w.theme, THEMES[1])
        self.click("nav:settings")
        self.w.settings.setValue("theme", "Ночная трасса")
        self.w.close()
        self.w = self.open()
        self.assertEqual(self.w.size(), C.QSize(1093, 614))
        self.assertEqual(self.w.theme, THEMES[0])
        self.assertEqual(self.w.page, "home")
        self.load.assert_not_called()

    def test_theme_keeps_graph(self):
        self.w.library("monitor")
        page = self.w.active
        page.seek(320)
        page.chart.zoom(0.5)
        page.play.click()
        self.assertIsNone(self.w.findChild(W.QAbstractButton, "themeQuick"))
        self.w.change_theme(THEMES[1])
        self.assertIs(page, self.w.active)
        self.assertTrue(page.timer.isActive())
        self.assertEqual(page.chart.end - page.chart.begin, 300)
        self.assertEqual(self.w.seconds, 320)
        page.pause()
        self.load.assert_not_called()

    def test_sizes_and_overflow(self):
        for profile in (None, "logan", "kalina"):
            if profile:
                self.w.enter_demo(profile)
            for size in SIZES:
                self.w.resize(*size)
                flush()
                self.assertEqual(self.w.size().toTuple(), size)
                self.assertEqual(self.w.scroll.horizontalScrollBar().maximum(), 0, size)
                self.assertEqual(self.w.shell.bottom.isVisible(), size[0] <= 900)
                self.assertEqual(self.w.shell.rail.isVisible(), size[0] > 900)
                self.assertTrue(self.w.active.hero.art_rect().isValid())
        self.load.assert_not_called()

    def test_keyboard_scroll_and_focus(self):
        self.click("demo")
        w = self.w
        bar = w.scroll.verticalScrollBar()
        QTest.keyClick(w, C.Qt.Key_PageDown)
        self.assertGreater(bar.value(), 0)
        bar.setValue(0)
        pt = C.QPointF(30, 40)
        wheel = G.QWheelEvent(
            pt,
            pt,
            C.QPoint(),
            C.QPoint(0, -120),
            C.Qt.NoButton,
            C.Qt.NoModifier,
            C.Qt.NoScrollPhase,
            False,
        )
        APP.sendEvent(w.scroll.viewport(), wheel)
        self.assertGreater(bar.value(), 0)
        start = w.active.findChild(W.QAbstractButton, "primary")
        start.setFocus()
        flush()
        QTest.keyClick(start, C.Qt.Key_Tab)
        second = w.active.findChild(W.QAbstractButton, "secondary")
        self.assertIs(w.focusWidget(), second)
        item = w.active.findChild(W.QAbstractButton, "issue:P0301")
        item.setFocus()
        flush()
        QTest.keyClick(item, C.Qt.Key_Return)
        flush()
        self.assertTrue(w.sheet.isVisible())
        QTest.keyClick(w.sheet, C.Qt.Key_Escape)
        flush()
        self.assertIs(w.focusWidget(), item)
        self.load.assert_not_called()

    def test_more_and_all_sections(self):
        self.w.resize(390, 844)
        flush()
        self.click("nav:more")
        self.click("settings")
        self.assertEqual(self.w.page, "settings")
        self.w.resize(1366, 768)
        self.w.enter_demo("logan")
        for key in PAGES:
            self.click("nav:" + key)
            self.assertEqual(self.w.page, key)
        self.load.assert_not_called()

    def test_resources(self):
        for weight in (True, False):
            self.assertEqual(G.QFontInfo(font(14, weight)).family(), "Inter")
        for key in ICONS:
            self.assertFalse(glyph(key, "#ffffff", 19, 1.5).isNull())
        self.assertEqual(len(ICONS), 61)
        self.assertEqual(scenario("kalina").km, 112430)

    def test_monochrome_vehicle_contours(self):
        for small, dark in ((False, False), (True, False), (True, True)):
            images = []
            for profile in ("logan", "kalina"):
                image = G.QImage(300, 112, G.QImage.Format_ARGB32_Premultiplied)
                image.fill(C.Qt.transparent)
                with G.QPainter(image) as painter:
                    draw_vehicle(
                        painter, C.QRectF(image.rect()), profile, small=small, dark=dark
                    )
                self.assertTrue(image.isGrayscale())
                # Середина кузова прозрачная, внизу проходит контур порога.
                self.assertEqual(image.pixelColor(150, 65).alpha(), 0)
                self.assertGreater(image.pixelColor(150, 82).alpha(), 0)
                images.append(image)
            self.assertNotEqual(*images)

    def test_backup_integrity(self):
        path = self.dir / "copy.sqlite3"
        with closing(sqlite3.connect(path)) as copy:
            self.lib.db.backup(copy)
            self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        with closing(Library(path)) as restored:
            for profile in ("logan", "kalina"):
                car = restored.car(profile)
                self.assertEqual(len(car.trips()), 7)
                for entry in car.trips():
                    self.assertEqual(len(car.trip(entry["id"]).record.frames), 61)
        self.load.assert_not_called()
