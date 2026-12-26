"""Взаимодействие с новыми экранами на временной библиотеке Qt."""

import json
import time
from unittest.mock import patch
from qa.offline import install
from qa.qt_tests import C, W, flush, QTest, test_basic
from qa.overview_tests import WindowCase
from qa.release_views import click, scene
from garage import __version__
from garage import series, engine, engine_log, virtual_config, service, history
from garage.usb import UsbError
from garage_qt import systems, exchange
from garage_qt.reports import to_pdf
from garage_qt.demo_data import build


def setUpModule():
    install()


class Release(WindowCase):
    def setUp(self):
        super().setUp()
        self.w.enter_demo("logan")
        flush()

    def tearDown(self):
        self.assertFalse(self.errors, self.errors)

    def test_graph(self):
        w = self.w
        scene(w, "overlay")
        tl = w.active.timeline
        self.assertEqual(tl.second, 2)
        self.assertEqual(w.active.overlay.samples[tl.position], 0)
        self.assertEqual(w.active.overlay.axis.labelText, "Скорость, км/ч")
        self.assertEqual(
            tuple(w.lab.samples[w.demo.session][300]),
            (1500, 76, 0, 14.2, 3.1, 1.6, 28, 34),
        )
        for i in range(8):
            click(w, "metric:" + str(i))
            self.assertEqual(w.active.chart.metric_index, i)
        click(w, "zoom:1")
        self.assertEqual(tl.span, 60)
        speed = w.active.findChild(W.QComboBox, "speed")
        for k in (1, 2, 5, 10):
            speed.setCurrentIndex(speed.findData(k))
            self.assertEqual(tl.speed, k)
        w.active.findChild(W.QSlider, "seek").setValue(120)
        self.assertEqual(tl.position, 120)
        click(w, "record")
        w.active.findChild(W.QSlider, "seek").setValue(510)
        self.assertLess(tl.position, 510)
        click(w, "record")
        self.assertEqual(tl.clips[0].start, 120)
        click(w, "restart")
        click(w, "snapshot")
        click(w, "clip:0")
        click(w, "jump")
        self.assertEqual(tl.position, 120)
        click(w, "clip:1")
        click(w, "eraseClip")
        w.sheet.reject()
        flush()
        self.assertEqual(len(tl.clips), 2)
        click(w, "clip:1")
        click(w, "eraseClip")
        click(w, "eraseYes")
        self.assertEqual(len(tl.clips), 1)
        scene(w, "gap")
        samples = w.active.chart.samples
        self.assertEqual(
            [i for i, v in enumerate(samples) if v is None], list(range(300, 314))
        )
        self.assertEqual(len(w.active.chart.parts), 4)

    def test_mark_export_pause(self):
        w = self.w
        scene(w, "mark")
        tl = w.active.timeline
        w.sheet.findChild(W.QPlainTextEdit, "note").setPlainText("Толчок")
        click(w, "save")
        clip = tl.clips[0]
        self.assertEqual((clip.start, clip.end, clip.text), (270, 330, "Толчок"))
        for fmt in ("json", "csv"):
            click(w, "clip:0")
            path = self.dir / ("Событие." + fmt)
            with patch.object(
                W.QFileDialog, "getSaveFileName", return_value=(str(path), "")
            ):
                click(w, fmt)
            if fmt == "json":
                self.assertEqual(
                    len(json.loads(path.read_text(encoding="utf-8"))["points"]), 61
                )
            else:
                self.assertEqual(
                    len(path.read_text(encoding="utf-8-sig").splitlines()), 62
                )
        click(w, "flow")
        self.assertTrue(w.active.timer.isActive())
        click(w, "play")
        click(w, "zoom:10")
        self.assertFalse(w.active.timer.isActive())
        click(w, "play")
        click(w, "record")
        w.navigate("history")
        self.assertIsNone(tl.start)
        w.navigate("monitor")
        self.assertFalse(w.active.timer.isActive())

    def test_reports(self):
        w = self.w
        scene(w, "owner")
        root = w.active
        self.assertIn("Для владельца", root.html)
        self.assertIn(f"Garage {__version__}", root.html)
        self.assertTrue(self.w.windowTitle().startswith(f"Garage {__version__} "))
        click(w, "report:shop")
        self.assertIn("Обмен с блоком", root.html)
        self.assertIn("7E9", root.html)
        self.assertNotIn("Замена масла", root.html)
        click(w, "incService")
        self.assertIn("Замена масла", root.html)
        click(w, "incNotes")
        self.assertIn("Замена масла", root.html)
        path = self.dir / "Печать.pdf"
        to_pdf(path, root.html)
        self.assertTrue(path.read_bytes().startswith(b"%PDF-"))
        choice = root.findChild(W.QComboBox, "reportSelect")
        choice.setCurrentIndex(choice.count() - 1)
        self.assertNotEqual(w.demo.session, root.session_id)
        w.example("partial")
        w.navigate("reports")
        self.assertIn("P0301", w.active.html)
        self.assertNotIn("P0133", w.active.html)
        self.assertIn("Учебные", w.active.html)
        for k in ("ok", "log", "partial", "prior", "repair", "clean"):
            doc, _ = build(k)
            exchange.export_json(self.dir / (k + ".json"), doc)
            extended = exchange.training_document(k)
            path = self.dir / (k + "-full.json")
            exchange.export_json(path, extended)
            self.assertEqual(exchange.read_session(path)[0], extended)
            extended["model"]["0142"] = 100
            with self.assertRaises(UsbError) as rejected:
                exchange.describe(extended)
            self.assertIn("не совпадают", str(rejected.exception))
        self.load.assert_not_called()

    def test_book(self):
        w = self.w
        scene(w, "new-job")
        book = w.lab.book
        key = w.demo.vehicle_id
        self.assertEqual(sum(j.cents for j in book.entries(key).values()), 821000)
        click(w, "save")
        self.assertIsNotNone(w.sheet)
        w.sheet.findChild(W.QLineEdit, "title").setText("Тест")
        click(w, "save")
        n = max(book.entries(key))
        click(w, "job:" + str(n))
        click(w, "compareJob")
        self.assertIsNotNone(w.sheet.findChild(W.QComboBox, "pair"))
        click(w, "compareJob")
        self.assertIn("openBefore", w.sheet.actions)
        click(w, "report")
        self.assertIn("Изменения с", w.active.html)
        w.navigate("care")
        click(w, "job:" + str(n))
        click(w, "editJob")
        w.sheet.findChild(W.QLineEdit, "cost").setText("1,35")
        click(w, "save")
        self.assertEqual(book.entries(key)[n].cents, 135)
        click(w, "job:" + str(n))
        click(w, "delJob")
        w.sheet.reject()
        flush()
        self.assertIn(n, book.entries(key))
        click(w, "job:" + str(n))
        click(w, "delJob")
        click(w, "removeJob")
        self.assertNotIn(n, book.entries(key))
        click(w, "job:1")
        click(w, "complete")
        click(w, "save")
        self.assertTrue(book.entries(key)[1].closed)
        click(w, "cat:Шины")
        self.assertIsNone(w.active.findChild(W.QAbstractButton, "job:1"))
        w.reminder()
        self.assertNotIn("notify", w.sheet.actions)

    def test_systems(self):
        w = self.w
        scene(w, "systems")
        item = w.lab.check(w.demo.session)
        self.assertEqual(systems.units(w, item)["SRS"]["status"], "Не проверено")
        click(w, "extended")
        w.sheet.reject()
        self.assertFalse(w.lab.extended)
        click(w, "extended")
        click(w, "doExtended")
        units = systems.units(w, item)
        self.assertEqual(
            [units[k]["status"] for k in ("SRS", "BCM", "EPS")],
            ["Нет ответа", "Частично", "Не поддержан"],
        )
        for k in units:
            click(w, "unit:" + k)
            w.sheet.reject()
            flush()
        w.navigate("fw")
        path = self.dir / "идентификаторы.json"
        with patch.object(
            W.QFileDialog, "getSaveFileName", return_value=(str(path), "")
        ):
            click(w, "fwfile")
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(set(doc["units"]), {"ECM", "ABS", "BCM"})
        self.assertNotIn("P0301", str(doc))
        w.example("ok")
        self.assertEqual(
            systems.units(w, w.lab.check(w.demo.session))["ABS"]["status"],
            "Не проверено",
        )

    def test_assistant(self):
        w = self.w
        scene(w, "freeze")
        click(w, "ask:P0301")
        sid = w.demo.session
        entry = w.active.findChild(W.QLineEdit, "chat")
        self.assertIn("компрессия", w.chats[sid][-1][1])
        entry.setText("P0133")
        QTest.keyClick(entry, C.Qt.Key_Return)
        self.assertIn("кислорода", w.chats[sid][-1][1])
        click(w, "prompt")
        self.assertEqual(len(w.chats[sid]), 2)
        old = w.lab.check(sid).memo
        click(w, "noteChat")
        QTest.keyClick(w.sheet, C.Qt.Key_Escape)
        flush()
        self.assertEqual(w.lab.check(sid).memo, old)
        click(w, "clearChat")
        self.assertFalse(w.chats[sid])
        w.example("ok")
        w.navigate("assistant")
        self.assertNotIn(
            "P0301", w.active.findChild(W.QPlainTextEdit, "dialogue").toPlainText()
        )
        click(w, "report:shop")
        self.assertNotIn("P0301", w.active.html)
        self.load.assert_not_called()

    def test_config(self):
        w = self.w
        scene(w, "config")
        for k in ("trip", "clock", "temp", "comfort", "follow"):
            QTest.keyClick(
                w.active.findChild(W.QAbstractButton, "setting:" + k), C.Qt.Key_Space
            )
        for k in ("light", "delay"):
            QTest.keyClick(
                w.active.findChild(W.QSlider, "setting:" + k), C.Qt.Key_Right
            )
        state = w.training_config["logan"]
        self.assertEqual(len(virtual_config.diff(state.current, state.draft)), 7)
        click(w, "preview")
        w.sheet.reject()
        self.assertEqual(state.current, state.original)
        click(w, "makecopy")
        w.sheet.findChild(W.QLineEdit, "copy").setText("До изменений")
        click(w, "save")
        click(w, "config:functions")
        click(w, "preview")
        click(w, "apply")
        self.assertEqual(len(state.revisions), 1)
        click(w, "config:copies")
        click(w, "restore:" + str(state.copies[0][0]))
        click(w, "apply")
        self.assertEqual(state.current, state.original)
        click(w, "undo")
        click(w, "apply")
        self.assertNotEqual(state.current, state.original)
        click(w, "factory")
        click(w, "apply")
        self.assertEqual(
            virtual_config.PanelState(w.config_path, "logan").current, state.original
        )
        self.load.assert_not_called()

    def test_trace_window(self):
        w = self.w
        from garage_qt.monitor import view_trace

        doc = series.trace_document(
            "6",
            [dict(t=1.2, pid=12, raw=["7E8 04 41 0C 17 70"], values={"7E8": 1500})],
            [1.2],
        )
        view_trace(w, doc, "Проверка")
        w.sheet.findChild(W.QComboBox, "ranges").setCurrentIndex(1)
        path = self.dir / "Выгрузка.json"
        with patch.object(
            W.QFileDialog, "getSaveFileName", return_value=(str(path), "")
        ):
            click(w, "save:json")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), doc)
        self.load.assert_not_called()

    def test_usb_route_without_profile(self):
        w = self.w
        w.leave_demo()
        test_basic.responses(self.dev)
        w.open_usb()
        d = w.adapter
        self.assertTrue(d.profile.isHidden())
        self.assertEqual(d.profile.currentIndex(), -1)
        self.load.assert_not_called()

        def wait():
            for _ in range(500):
                if not d.busy:
                    return
                QTest.qWait(10)
                time.sleep(0.005)
            self.fail("Истекло время проверки модели")

        d.scan()
        wait()
        d.port.setCurrentIndex(0)
        d.baud.setCurrentIndex(0)
        with patch("garage_qt.adapter.confirm", return_value=True):
            d.probe()
            wait()
            self.assertTrue(d.basic.isEnabled())
            d.basic.click()
            wait()
        self.assertFalse(d.basic.isEnabled())
        self.assertNotIn("0900", self.dev.sent)
        self.assertIsNone(self.sessions()[0]["profile"])
        d.reject()
        flush()
        w.private = True
        w.open_usb()
        self.assertFalse(w.adapter.remember.isEnabled())
        w.adapter.reject()

    def test_card_selector(self):
        w = self.w
        for key, name in (("tune", "profile"), ("care", "carService")):
            for width in (1366, 1093, 911):
                w.resize(width, 768)
                w.navigate(key)
                flush()
                combo = w.active.findChild(W.QComboBox, name)
                self.assertGreaterEqual(
                    combo.width(),
                    combo.fontMetrics().horizontalAdvance(combo.currentText()) + 44,
                )
                self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0)

    def test_owner(self):
        w = self.w
        w.leave_demo()
        test_basic.responses(self.dev)
        s = engine.read_vehicle(
            "COM12", 38400, confirmed=True, vehicle_confirmed=True, basic_confirmed=True
        )
        self.assertIsNone(engine_log.exact_session(s.session_id)["vehicle_id"])
        self.assertIsNone(history.catalog()[1][0].vehicle_id)
        self.assertFalse(service.Book().rows)
        w.navigate("history")
        w.active.refresh(s.session_id)
        self.assertTrue(w.active.trace.isHidden())
        click(w, "open:reports")
        for _ in range(100):
            if w.active.findChild(W.QTextBrowser, "report"):
                break
            QTest.qWait(15)
        area = w.active.findChild(W.QTextBrowser, "report")
        self.assertIn("Запись USB", area.toPlainText())
        self.assertNotIn("Учебные", area.toPlainText())
        self.assertEqual(self.dev.closed, 1)
