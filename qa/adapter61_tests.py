"""Проверка окон Garage 6.1 на программной модели без физических портов."""

import os
from unittest.mock import patch

from qa.first_tests import C, W, ROOT, WizardCase, QTest, flush, texts
from garage import adapter_store as store, adapter_check as meter, series
from garage_qt.adapter_card import AdapterCard
from test_adapter61 import Wire, MAP11, RPM11


class Adapter61(WizardCase):
    def setUp(self):
        super().setUp()
        self.w.adapter_model = True
        self.w.set_mode(False)
        self.copy = self.enterContext(patch("garage_qt.log_preview.clipboard"))
        self.settle()

    def capture(self, key):
        self.settle()
        card = self.w.sheet
        self.assertIsInstance(card, AdapterCard)
        self.assertEqual(card.area.horizontalScrollBar().maximum(), 0)
        if os.getenv("GARAGE61_SHOTS"):
            self.assertTrue(
                card.grab().save(str(ROOT / "qa" / ("6.1-" + key + ".png")))
            )

    def test_G61_01_open_and_refuse(self):
        w = self.w
        w.open_usb()
        d = w.adapter
        d.card_button.setFocus()
        flush()
        QTest.keyClick(d.card_button, C.Qt.Key_Return)
        flush()
        self.assertIsInstance(w.sheet, AdapterCard)
        self.assertFalse(w.sheet.actions["inspectAdapter"].isEnabled())
        self.load.assert_not_called()
        QTest.keyClick(w.sheet, C.Qt.Key_Escape)
        flush()
        self.assertTrue(d.isVisible())
        d.scan()
        self.wait(lambda: not d.busy)
        d.baud.setCurrentIndex(2)
        self.assertIn("Windows видит", d.note.text())
        with patch("garage_qt.adapter.confirm", return_value=False) as consent:
            d.probe()
            d.show_card()
            flush()
            w.sheet.actions["inspectAdapter"].click()
            flush()
            self.assertEqual(consent.call_count, 2)
            self.assertIn("ATI → ATRV → ATDPN", consent.call_args.args[2])
        self.assertFalse(self.dev.opened)
        self.assertFalse(store.history("model"))

    def test_G61_03_owner(self):
        d = self.probe()
        self.dev.responses.update(ATRV=b"12.4V", ATDPN=b"A0")
        d.card_button.click()
        flush()
        card = self.w.sheet
        self.assertEqual(card.current.mode, "probe")
        card.actions["inspectAdapter"].click()
        self.wait(lambda: not d.busy)
        self.assertEqual(self.dev.sent, ["ATI", "ATI", "ATRV", "ATDPN"])
        self.assertEqual(self.dev.closed, 2)
        self.assertFalse(self.log.exists())
        d.show_card()
        flush()
        c = self.w.sheet
        self.assertIn("12,4 В", texts(c))
        self.assertIn("автоматический поиск", texts(c))
        self.assertNotIn("Обмен подтверждён", texts(c))
        self.capture("owner")
        c.actions["checkDetails"].click()
        flush()
        self.assertTrue(c.more.isVisible())
        c.actions["back"].click()
        flush()
        self.assertTrue(d.verified)
        d.baud.setCurrentIndex(0)
        self.assertIsNone(d.verified)
        self.assertFalse(d.basic.isEnabled())
        self.assertEqual(len(self.dev.opened), 2)

    def test_G61_04_setup_failure(self):
        d = self.probe()
        self.dev.responses["ATCAF1"] = b"?"
        d.basic.click()
        self.wait(lambda: not d.busy)
        self.assertIn("настройке", d.result.toPlainText())
        self.assertNotIn("0100", self.dev.sent)
        d.show_card()
        flush()
        c = self.w.sheet
        c.actions["checkDetails"].click()
        flush()
        self.assertIn("ATCAF1", c.more.findChild(W.QPlainTextEdit).toPlainText())
        c.area.verticalScrollBar().setValue(0)
        self.capture("failure")
        self.assertNotIn("0100", self.dev.sent)

    def test_G61_10_restart_delete_private(self):
        self.w.set_private(True)
        dev = self.driver.ports.return_value[0]
        self.driver.ports.return_value.append(
            type(dev)(**{**vars(dev), "device": "COM7"})
        )
        self.w.open_usb()
        d = self.w.adapter
        d.scan()
        self.wait(lambda: not d.busy)
        self.assertEqual(d.port.currentIndex(), -1)
        d.port.setCurrentIndex(0)
        d.baud.setCurrentIndex(2)
        d.probe()
        self.wait(lambda: not d.busy)
        self.assertTrue(d.verified)
        d.port.setCurrentIndex(1)
        self.assertFalse(d.verified)
        self.assertFalse(any("usbRates" in key for key in self.w.settings.allKeys()))
        d.reject()
        flush()
        w = self.open()
        w.adapter_model = True
        w.navigate("tune")
        self.settle()
        w.active.findChild(W.QAbstractButton, "myAdapter").click()
        flush()
        self.assertEqual(w.sheet.current.mode, "probe")
        with patch("garage_qt.adapter_card.confirm", return_value=True):
            w.sheet.actions["forgetCheck"].click()
        flush()
        self.assertFalse(store.history("model"))
        self.assertEqual(self.dev.sent, ["ATI"])

    def prepare_pair(self):
        from garage import history, engine

        device = Wire()
        self.dev = self.driver.device.return_value = device
        device.responses.update({"0100": MAP11, "010C": RPM11})

        def pause(t):
            device.now += t

        def run():
            return engine.read_monitor(
                "COM12",
                38400,
                confirmed=True,
                vehicle_confirmed=True,
                monitor_confirmed=True,
                parameters=(12,),
                duration=1,
            )

        with (
            patch.object(meter, "monotonic", lambda: device.now),
            patch.object(series, "monotonic", lambda: device.now),
            patch.object(series, "sleep", pause),
        ):
            a, b = [
                store.record(meter.Check("monitor", 38400, "model"), run)
                for i in range(2)
            ]
        car = history.bind(a.session_id, new={"name": "Учебная машина"})
        history.bind(b.session_id, car)
        return a, b

    def test_G61_11_compare_bound(self):
        from garage import history, review_store, review, engine_log

        a, b = self.prepare_pair()
        for session in (a, b):
            item = history.check_from_row(engine_log.exact_session(session.session_id))
            review_store.save(item, review.Context(phase="warm", mode="idle"))
        before = list(self.dev.bytes)
        self.w.set_mode(True)
        card = AdapterCard(self.w)
        flush()
        selector = card.findChild(W.QComboBox, "compareChecks")
        selector.setCurrentIndex(1)
        flush()
        self.assertIn("Второй снимок", texts(card))
        self.assertEqual(texts(card).count("3,33 Гц"), 2)
        history.bind(b.session_id, None)
        selector.setCurrentIndex(0)
        selector.setCurrentIndex(1)
        flush()
        self.assertIn("Сравнение ограничено", texts(card))
        self.assertEqual(before, self.dev.bytes)

    def check_pair(self):
        self.prepare_pair()
        before = list(self.dev.bytes)
        self.w.set_mode(True)
        card = AdapterCard(self.w)
        flush()
        selector = card.findChild(W.QComboBox, "compareChecks")
        selector.setCurrentIndex(1)
        flush()
        self.assertIn(meter.NEED_CONDITIONS, texts(card))
        self.assertEqual(texts(card).count("3,33 Гц"), 2)
        card.actions["clarifyConditions"].click()
        flush()
        dlg = self.w.sheet
        for key in ("phase0", "phase1", "mode0", "mode1"):
            box = dlg.findChild(W.QComboBox, key)
            box.setCurrentIndex(
                box.findData("warm" if key.startswith("phase") else "idle")
            )
        dlg.findChild(W.QAbstractButton, "saveConditions").click()
        flush()
        self.assertIs(card, self.w.sheet)
        self.assertEqual(selector.currentIndex(), 1)
        self.assertIn("Условия сопоставимы", texts(card))
        self.assertEqual(before, self.dev.bytes)
        return card

    def test_G611_07_edit(self):
        card = self.check_pair()
        self.assertEqual(texts(card).count("Прогретый двигатель"), 2)

    def test_G611_08_reopen(self):
        self.check_pair().reject()
        flush()
        w = self.open()
        w.adapter_model = True
        card = AdapterCard(w)
        flush()
        card.findChild(W.QComboBox, "compareChecks").setCurrentIndex(1)
        flush()
        self.assertIn("Условия сопоставимы", texts(card))
        card.actions["clarifyConditions"].click()
        flush()
        self.assertEqual(texts(w.sheet).count("Условия указаны владельцем"), 2)
        w.sheet.reject()
        flush()
        card.reject()

    def test_G611_09_cancel_offline(self):
        card = self.check_pair()
        before = list(self.dev.bytes)
        card.actions["clarifyConditions"].click()
        flush()
        self.w.sheet.findChild(W.QComboBox, "phase1").setCurrentIndex(0)
        QTest.keyClick(self.w.sheet, C.Qt.Key_Escape)
        flush()
        self.assertIn("Условия сопоставимы", texts(card))
        self.assertEqual(before, self.dev.bytes)

    def test_G61_12_preview_clipboard_file(self):
        d = self.probe()
        self.dev.responses["ATRV"] = b"C:\\Users\\SECRET-ID COM12 XTA11111111111111"
        d.inspect()
        self.wait(lambda: not d.busy)
        self.assertNotIn("SECRET-ID", d.result.toPlainText())
        d.show_card()
        flush()
        c = self.w.sheet
        c.actions["checkLog"].click()
        self.settle()
        p = self.w.sheet
        self.assertTrue(p.payload, p.volume.text())
        text = p.preview.toPlainText()
        self.assertIn("Ошибка формата", text)
        self.assertNotRegex(text, "SECRET|Users|COM12|XTA111|0902|49 02")
        self.copy.assert_not_called()
        p.copy()
        self.copy.assert_called_once_with(text)
        path = self.dir / "export.txt"
        with patch.object(
            W.QFileDialog, "getSaveFileName", return_value=(str(path), "")
        ):
            p.save()
        self.assertEqual(path.read_text(encoding="utf-8"), text)
        p.reject()
        flush()
        self.assertIs(self.w.sheet, c)
        self.assertEqual(len(self.dev.opened), 2)
        self.assertFalse(self.dev.is_open)

    def test_G61_13_modes_and_scale(self):
        self.w.set_mode(True)
        device = Wire()
        self.dev = self.driver.device.return_value = device
        device.responses.update({"0100": MAP11, "010C": RPM11})
        d = self.probe()
        d.duration.setValue(1)
        for pid, field in d.params.items():
            field.setChecked(pid == 12)

        def pause(_, seconds):
            device.now += seconds
            return False

        from threading import Event

        original = Event.wait

        def delay(event, timeout=None):
            if timeout == 0.25 and event is d.cancel:
                return pause(event, timeout)
            return original(event, timeout)

        with (
            patch.object(meter, "monotonic", lambda: device.now),
            patch.object(series, "monotonic", lambda: device.now),
            patch.object(Event, "wait", delay),
        ):
            d.capture.click()
            self.wait(lambda: not d.busy)
            self.settle()
        sid = self.w.selection.sid
        self.assertTrue(sid)
        self.assertEqual(device.sent.count("010C"), 4)
        self.w.navigate("tune")
        self.settle()
        before = list(device.bytes)
        self.w.active.findChild(W.QAbstractButton, "myAdapter").click()
        self.settle()
        c = self.w.sheet
        self.assertEqual(c.current.sid, sid)
        self.assertIn("3,33 Гц", texts(c))
        self.capture("expert")
        QTest.keyClick(c, C.Qt.Key_Tab)
        self.assertIsNotNone(c.focusWidget())
        self.w.set_mode(False)
        flush()
        self.assertNotIn("3,33 Гц", texts(c))
        self.assertEqual(c.current.sid, sid)
        QTest.keyClick(c, C.Qt.Key_Escape)
        self.settle()
        self.assertEqual(self.w.selection.sid, sid)
        for size in ((911, 512), (390, 844)):
            self.w.resize(*size)
            flush()
            card = AdapterCard(self.w)
            flush()
            self.assertEqual(card.area.horizontalScrollBar().maximum(), 0)
            card.reject()
            flush()
        self.assertEqual(before, device.bytes)

    def test_G61_14_isolation(self):
        d = self.probe()
        d.reject()
        flush()
        self.assertFalse(store.history("usb"))
        self.w.set_mode(True)
        self.w.scenarios()
        self.w.navigate("tune")
        self.settle()
        with patch.object(store, "history", side_effect=AssertionError):
            self.w.active.findChild(W.QAbstractButton, "myAdapter").click()
            flush()
            self.assertIn("учебные данные", texts(self.w.sheet))
            self.assertNotIn("inspectAdapter", self.w.sheet.actions)
        self.assertEqual(self.dev.sent, ["ATI"])
