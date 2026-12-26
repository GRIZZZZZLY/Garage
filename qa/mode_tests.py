"""Оба режима и все выходы локального журнала. Только подменный буфер."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
import os
from qa.first_tests import WizardCase, texts
from qa.qt_tests import C, W, ROOT, Window, flush, QTest
from qa.log_tests import hostile, long_trace
from garage import diagnostic_log as log, review_demo, review
from garage_qt.log_preview import open_log
from garage_qt.telemetry import view, example


class Views(WizardCase):
    def setUp(self):
        super().setUp()
        self.w.set_mode(False)
        self.settle()
        self.copy = self.enterContext(patch("garage_qt.log_preview.clipboard"))

    def capture(self, key, obj=None):
        prefix = os.getenv("GARAGE_SHOTS")
        if prefix:
            flush()
            self.assertTrue(
                (obj or self.w).grab().save(str(ROOT / "qa" / f"{prefix}-{key}.png"))
            )

    def test_V01_02(self):
        for name, old in [("clean", False), ("used", True)]:
            file = self.dir / (name + ".ini")
            if old:
                prefs = C.QSettings(str(file), C.QSettings.IniFormat)
                prefs.setValue("windowSize", C.QSize(1200, 760))
                prefs.setValue("smooth", False)
                prefs.sync()
            for step in (0, 1):
                w = Window(self.lib, file)
                w.setAttribute(C.Qt.WA_DontShowOnScreen)
                w.show()
                flush()
                self.assertEqual(w.expert, old and not step)
                if old:
                    self.assertFalse(w.smooth)
                if w.expert:
                    QTest.keyClick(w, C.Qt.Key_M, C.Qt.ControlModifier)
                    flush()
                    self.assertFalse(w.expert)
                self.assertEqual(
                    len(w.active.findChildren(W.QAbstractButton, "primary")), 1
                )
                self.assertIsNotNone(w.active.findChild(W.QAbstractButton, "tryDemo"))
                self.assertIsNone(w.selection.sid)
                w.close()
                w.deleteLater()
                flush()
        self.capture("start")
        self.click("primary")
        self.capture("wizard", self.w.adapter)
        self.w.adapter.reject()
        self.load.assert_not_called()

    def test_V03_04(self):
        w = self.w
        self.click("tryDemo")
        sid = w.demo.session
        self.capture("owner")
        self.assertIn("Стоп-кадр P0301", texts(w.active))
        w.shell.mode.setCurrentIndex(1)
        self.settle()
        self.assertTrue(w.expert)
        self.assertEqual(w.active.session_id, sid)
        self.capture("expert")
        self.click("analyse")
        d = w.sheet
        d.scene.setCurrentIndex(d.scene.findData("trip"))
        d.mode_button.click()
        self.assertIn("5 из 6", d.top.text())
        self.assertNotIn("7E9", d.top.text())
        self.capture("partial", d)
        d.mode_button.click()
        self.assertIn("7E9", d.top.text())
        d.scene.setCurrentIndex(d.scene.findData("cold"))
        prior = d.prior.currentData()
        d.mode_button.click()
        self.assertTrue(prior)
        self.assertEqual(d.prior.currentData(), prior)
        d.scene.setCurrentIndex(0)
        d.phase.setCurrentIndex(1)
        previous = d.inputs()
        w.set_mode(True)
        self.assertEqual(d.inputs(), previous)
        self.assertTrue(d.dirty)
        d.discard_changes()
        flush()
        view(w, example(), "Учебные данные")
        d = w.sheet
        v = d.findChild(W.QDoubleSpinBox, "interval00")
        v.setValue(2)
        w.set_mode(False)
        self.assertEqual(v.value(), 2)
        self.assertIs(d, w.sheet)
        self.assertEqual(w.demo.session, sid)
        self.load.assert_not_called()

    def test_V04_stop(self):
        self.dev.responses["0100"] = b"7E8 06 41 00 08 10 00 00"
        d = self.probe()
        d.capture.click()
        self.wait(lambda: "010C" in self.dev.sent)
        self.w.set_mode(True)
        self.assertTrue(d.stop_button.isVisible() and not self.w.expert)
        d.stop_button.click()
        self.wait(lambda: not d.busy)
        self.settle()
        self.assertTrue(self.w.expert)
        self.assertEqual(self.dev.closed, 2)
        self.assertEqual(len(self.sessions()), 1)

    def test_V05_06_16(self):
        w = self.w
        for expert in [True, False]:
            w.set_mode(expert)
            self.assertEqual(
                sum(not b.isHidden() for b in w.tabs.values()), 9 if expert else 6
            )
            self.assertFalse(
                any(
                    "помощник" in x.text().lower()
                    for x in w.findChildren(W.QAbstractButton)
                )
            )
        w.navigate("assistant")
        self.assertEqual(w.page, "home")
        w.scenarios()
        for expert in (True, False):
            w.set_mode(expert)
            self.assertIn("P0301", texts(w.active))
        w.leave_demo()
        self.settle()
        self.assertFalse(w.in_demo)
        self.assertNotIn("P0301", texts(w.active))
        w.example("ok")
        w.navigate("assistant")
        self.assertNotIn("P0301", texts(w.active))
        self.assertIn("Kalina", texts(w.active))
        self.assertFalse(hasattr(w, "chats"))
        self.load.assert_not_called()

    def test_V07(self):
        w = self.w
        w.open_usb()
        d = w.adapter
        ports = self.driver.ports.return_value
        saved = ports.pop()
        d.scan()
        self.wait(lambda: not d.busy)
        self.assertIn("драйвер", d.result.toPlainText())
        ports.append(saved)
        d.scan()
        self.wait(lambda: not d.busy)
        self.assertIn("Появились", d.result.toPlainText())
        ports.append(SimpleNamespace(device="COM6", vid=14, pid=25))
        d.scan()
        self.wait(lambda: not d.busy)
        self.assertEqual(d.port.currentIndex(), -1)
        self.assertEqual(d.baud.currentIndex(), -1)
        self.assertFalse(self.dev.opened)
        d.port.setCurrentIndex(0)
        d.baud.setCurrentIndex(0)
        with patch.object(self.dev, "open", side_effect=PermissionError):
            d.probe()
            self.wait(lambda: not d.busy)
        self.assertIn("Порт недоступен", d.result.toPlainText())
        d.reject()

    def test_V08(self):
        w = self.w
        w.open_usb()
        d = w.adapter
        d.scan()
        self.wait(lambda: not d.busy)
        d.baud.setCurrentIndex(2)
        with patch("garage_qt.adapter.confirm", return_value=False):
            d.probe()
        self.assertEqual(self.dev.sent, [])
        d.probe()
        self.wait(lambda: not d.busy)
        with patch("garage_qt.adapter.confirm", return_value=False):
            d.poll(basic=True)
        self.assertEqual(self.dev.sent, ["ATI"])
        d.remember.setChecked(True)
        with patch("garage_qt.adapter.confirm", side_effect=[False, True]):
            d.poll(basic=True)
        self.wait(lambda: not d.busy)
        self.settle()
        self.assertIn("03", self.dev.sent)
        w.set_private(True)
        self.poll()
        self.assertNotIn("0900", self.dev.sent)
        self.assertNotIn("0902", self.dev.sent)

    def test_V09_20(self):
        self.poll()
        w = self.w
        d = self.probe()
        self.dev.responses["0100"] = b"UNABLE TO CONNECT"
        d.basic.click()
        self.wait(lambda: not d.busy)
        self.assertIn("Адаптер ответил", d.result.toPlainText())
        self.assertIsNone(w.selection.sid)
        d.log_button.click()
        self.settle()
        self.assertIn("0100", w.sheet.payload.text)
        self.assertNotIn("P0301", w.sheet.payload.text)
        self.assertEqual(w.sheet.payload.counts["сеансы"], 1)
        w.sheet.reject()
        flush()
        d.reject()
        open_log(w)
        self.assertIsNone(w.sheet)
        self.assertIn("Откройте", w.status.text())
        self.copy.assert_not_called()

    def test_V11_19(self):
        self.partial()
        self.dev.responses["03"] = b"7E8 04 43 01 03 01\r7E9 02 43 00"
        self.dev.responses["020200"] = b"7E8 05 42 02 00 03 01\r7E9 05 42 02 00 00 00"
        item = self.poll()
        w = self.w
        self.assertIn("неполная", texts(w.active))
        self.assertIn("пропуски воспламенения", texts(w.active).lower())
        self.click("issue:P0301")
        w.sheet.findChild(W.QAbstractButton, "aiLog").click()
        self.settle()
        self.assertIn("Внимание на код P0301", w.sheet.payload.text)
        self.assertIn("7E9", w.sheet.payload.text)
        w.sheet.reject()
        flush()
        w.sheet.reject()
        flush()
        self.click("shopPdf")
        self.settle()
        self.click("aiLog")
        self.settle()
        self.assertIn("P0301", w.sheet.payload.text)
        w.sheet.reject()
        flush()
        w.navigate("history")
        self.settle()
        self.click("open:" + str(item.session_id))
        self.settle()
        self.click("aiLog")
        self.settle()
        self.assertEqual(w.sheet.item.session_id, item.session_id)
        self.assertIn("P0301", w.sheet.payload.text)
        self.copy.assert_not_called()

    def test_V14_19(self):
        doc = example()
        w = self.w
        view(w, doc, "Учебный пример")
        dlg = w.sheet
        dlg.findChild(W.QDoubleSpinBox, "interval00").setValue(2)
        dlg.findChild(W.QDoubleSpinBox, "interval01").setValue(18)
        dlg.findChild(W.QComboBox, "ranges").setCurrentIndex(2)
        dlg.findChild(W.QAbstractButton, "aiLog").click()
        self.settle()
        e = w.sheet.payload
        self.assertIn("2.0 с – 18.0 с", e.text)
        self.assertEqual(e.counts["точки"], len(doc["points"]))
        self.assertEqual(e.counts["пропуски"], 3)
        self.assertNotIn("Кодов нет", e.text)
        self.assertEqual(e.counts["метки"], 1)
        self.copy.assert_not_called()

    def test_V17_23(self):
        w = self.w
        w.scenarios()
        r = w.lab.check(w.demo.session)
        before = replace(
            r, session_id="before", started="2025-01-01T10:00:00", memo="Старая заметка"
        )
        other = replace(r, session_id="extra")
        d = open_log(
            w,
            r,
            previous=before.session_id,
            records=[
                before,
                r,
                other,
                replace(r, session_id="foreign", vehicle_id="other"),
            ],
        )
        self.settle()
        self.assertEqual(len(d.others), 2)
        for option, n in (("pair", 2), ("all", 3), ("one", 1)):
            d.scope.setCurrentIndex(d.scope.findData(option))
            self.settle()
            self.assertEqual(d.payload.counts["сеансы"], n)
            self.assertNotIn(before.memo, d.payload.text)
        self.copy.assert_not_called()

    def test_V22_24(self):
        w = self.w
        doc = long_trace()
        d = open_log(w, doc=doc)
        w.selection.new_request()
        self.settle()
        self.assertFalse(d.copy_all.isEnabled())
        d.reject()
        flush()
        self.copy.assert_not_called()
        d = open_log(w, doc=doc)
        self.settle()
        for i in range(len(d.payload.parts)):
            d.part.setCurrentIndex(i)
            self.assertEqual(d.preview.toPlainText(), d.payload.parts[i])
            d.copy_part.click()
        self.assertEqual(
            "".join(a.args[0] for a in self.copy.call_args_list), d.payload.text
        )
        self.check_save(d)

    def check_save(self, dlg):
        target = self.dir / "export.txt"
        with patch.object(
            W.QFileDialog, "getSaveFileName", return_value=(str(target), "")
        ):
            dlg.txt.click()
        self.assertTrue(target.is_file())
        self.assertEqual(target.read_bytes(), dlg.payload.text.encode())

    def test_V25_26_27_29(self):
        w = self.w
        e, markers = hostile()
        original = self.log.exists()
        with patch("webbrowser.open", side_effect=AssertionError) as browser:
            d = open_log(w, entry=e)
            self.settle()
            text = d.preview.toPlainText()
            self.assertTrue(text)
            self.assertFalse(any(m in text for m in markers))
            d.copy_all.click()
            self.copy.assert_called_once_with(text)
            self.assertIn("Скопировано", d.message.text())
            self.copy.side_effect = OSError(markers[0])
            d.copy_all.click()
            self.assertNotIn("Скопировано", d.message.text())
            self.assertFalse(any(m in texts(d) for m in markers))
            self.capture("refused", d)
            self.check_save(d)
            browser.assert_not_called()
        self.assertEqual(original, self.log.exists())
        self.load.assert_not_called()

    def test_V28(self):
        d = open_log(
            self.w, entry=log.Entry(review_demo.sample("trip"), trace={"format": "bad"})
        )
        self.settle()
        self.assertIsNone(d.payload)
        self.assertFalse(d.txt.isEnabled() or d.copy_all.isEnabled())
        self.assertIn("формат", d.volume.text())
        self.copy.assert_not_called()

    def test_V31(self):
        w = self.w
        w.scenarios()
        for width, height in [(1920, 1080), (1366, 768), (390, 820)]:
            w.resize(width, height)
            flush()
            self.assertTrue(w.shell.mode.isVisible())
            self.assertIn("Стоп-кадр P0301", texts(w.active))
            if width == 390:
                self.capture("narrow")
            d = open_log(w, review_demo.sample("trip"), context=review.Context("trip"))
            self.settle()
            self.assertTrue(d.copy_all.isVisible() and d.copy_all.isEnabled())
            self.assertTrue(d.rect().contains(d.copy_all.mapTo(d, C.QPoint(3, 3))))
            self.assertTrue(d.x_button.isVisible())
            if width == 1366:
                self.capture("preview", d)
                if os.getenv("GARAGE_SHOTS"):
                    (
                        ROOT / "qa" / (os.environ["GARAGE_SHOTS"] + "-example.txt")
                    ).write_text(d.payload.text, encoding="utf-8")
            QTest.keyClick(d, C.Qt.Key_Escape)
            flush()
            self.assertIsNone(w.sheet)
