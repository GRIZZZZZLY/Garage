"""Воспроизводимые переходы этапа 02. Только временные данные и симулятор."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from qa.offline import install
from qa.overview_tests import WindowCase
from qa.qt_tests import C, W, QTest, flush, THEMES
from garage_qt.adapter import Waiting, Wizard
from garage_qt.widgets import Ink, measure
from garage_qt.simulation import Endpoint, Simulation, METHODS, CASES, RATES


def setUpModule():
    install()


class VirtualChannel(TestCase):
    def test_only_checked_endpoint_and_one_shot(self):
        lab = Simulation()
        origin = Endpoint()
        for change in (
            dict(method="spp"),
            dict(method="ble"),
            dict(port="COM8"),
            dict(baud=9600),
            dict(case="noecu"),
        ):
            lab.select(origin)
            self.assertEqual(lab.verify(), "ELM327 v1.5")
            old = lab.begin()
            lab.select(replace(origin, **change))
            self.assertRaises(ValueError, lab.begin)
            self.assertRaises(ValueError, lab.finish, old, False)
            lab.select(origin)
            self.assertRaises(ValueError, lab.begin)
        lab.verify()
        ticket = lab.begin()
        self.assertRaises(ValueError, lab.begin)
        sid = lab.finish(ticket, False)
        self.assertRaises(ValueError, lab.finish, ticket, False)
        self.assertEqual(list(lab.records), [sid])
        lab.close()
        self.assertIsNone(lab.verified)
        self.assertIsNone(lab.live)

    def test_unknown_selection_and_ports(self):
        for invalid in (
            dict(method="other"),
            dict(port="COM1"),
            dict(baud=0),
            dict(case="test"),
        ):
            self.assertRaises(ValueError, Endpoint, **invalid)
        for rate in RATES:
            self.assertIsNone(Endpoint(port="COM8", baud=rate).probe())
            for method in METHODS:
                self.assertTrue(Endpoint(method=method, baud=rate).probe())


class WizardTests(WindowCase):
    def finish(self, w):
        super().finish(w)
        self.load.assert_not_called()

    def step(self):
        self.assertIsInstance(self.w.sheet, Waiting)
        self.w.sheet.complete()
        flush()
        self.assertFalse(self.errors, self.errors)

    def launch(self, case="log", method="usb"):
        self.w.wizard()
        self.assertIsInstance(self.w.sheet, Wizard)
        if method != self.w.sheet.endpoint.method:
            self.click("transport:" + method)
        self.w.sheet.sim.setCurrentIndex(list(CASES).index(case))
        self.click("verify")
        self.step()

    def read(self):
        self.click("read")
        self.step()

    def test_all_nine_through_both_steps(self):
        w = self.w
        seen = set()
        for case in CASES:
            with self.subTest(case=case):
                self.launch(case)
                self.assertIsNone(w.demo)
                self.assertEqual(set(w.lab.records), seen)
                if case != "absent":
                    self.assertIn("read", w.sheet.actions)
                    self.assertTrue(w.lab.version)
                    self.read()
                if case in ("absent", "noecu"):
                    self.assertEqual(
                        w.sheet.windowTitle(),
                        "Адаптер не найден"
                        if case == "absent"
                        else "Автомобиль не ответил",
                    )
                    self.assertIsNone(w.lab.live)
                    self.assertIsNone(w.demo)
                    self.click("cancel")
                    self.assertIsNone(w.sheet)
                    self.assertEqual(set(w.lab.records), seen)
                    continue
                d = w.demo
                self.assertEqual((d.kind, d.source), (case, "fixture"))
                self.assertNotIn(d.session, seen)
                self.assertEqual(w.active.session_id, d.session)
                self.assertIs(d, w.lab.records[d.session])
                seen.add(d.session)
                self.assertEqual(w.lab.live, None if case == "partial" else d.session)
                if case == "fresh":
                    self.click("cancel")
                if case in ("conflict", "missing", "fresh"):
                    self.assertFalse(d.linked)
                    self.assertFalse(d.profile)
                    self.assertIsNone(d.km)
                    self.assertTrue(d.warning)
                if case == "repair":
                    self.assertEqual(d.readings, (810, 88, 0, 14.2))
                    self.assertFalse(d.issues)
                    self.assertIn("не повторился", d.changes[0])
                if case == "ok":
                    self.assertEqual(d.protocol, "K-Line")
                    self.assertFalse(d.issues)
        self.assertEqual(len(seen), 7)
        self.assertFalse(self.log.exists())

    def test_no_driver_and_no_hidden_switch(self):
        w = self.w
        self.click("primary")
        self.assertFalse(w.in_demo)
        w.adapter.reject()
        w.navigate("settings")
        self.click("connect")
        self.assertTrue(w.in_demo)
        self.assertEqual(w.sheet.port.currentData(), "COM12")
        w.sheet.port.setCurrentIndex(1)
        w.sheet.baud.setCurrentIndex(2)
        self.click("verify")
        self.step()
        self.assertNotIn("read", w.sheet.actions)
        self.click("connect")
        self.assertEqual(w.sheet.endpoint.port, "COM8")
        self.assertEqual(w.sheet.endpoint.baud, 9600)
        self.click("transport:spp")
        self.click("verify")
        self.step()
        self.click("back")
        self.assertIsNone(w.lab.verified)
        self.click("transport:ble")
        self.click("verify")
        self.step()
        self.read()
        self.assertEqual(w.lab.sources[w.demo.session].method, "ble")
        self.click("connection")
        self.click("disconnect")
        self.assertIsNone(w.lab.verified)
        self.assertIsNone(w.demo)
        w.open_usb()
        self.assertIsNone(w.adapter)
        self.click("nav:diag")
        self.assertFalse(hasattr(w.active, "session_id"))
        self.click("demo")
        self.click("exit")
        self.assertFalse(w.in_demo)

    def test_cancel_decline_close_and_late_results(self):
        w = self.w
        w.wizard()
        self.click("verify")
        late = w.sheet
        QTest.keyClick(late, C.Qt.Key_Escape)
        late.complete()
        flush()
        self.assertIsNone(w.sheet)
        self.assertIsNone(w.lab.verified)
        self.launch()
        QTest.keyClick(w.sheet, C.Qt.Key_Escape)
        self.assertIsNone(w.lab.verified)
        self.launch()
        self.click("read")
        late = w.sheet
        self.click("cancel")
        late.complete()
        self.assertFalse(w.lab.records)
        self.assertIsNone(w.lab.pending)
        self.launch()
        self.click("read")
        w.close()
        flush()
        self.assertFalse(w.lab.records)
        self.assertIsNone(w.sheet)

    def test_real_timer_and_double_click(self):
        w = self.w
        w.wizard()
        for key in ("verify", "read"):
            b = w.sheet.actions[key]
            b.click()
            b.click()
            for _ in range(160):
                QTest.qWait(15)
                if not isinstance(w.sheet, Waiting):
                    break
            self.assertFalse(isinstance(w.sheet, Waiting))
        self.assertEqual(len(w.lab.records), 1)
        self.assertEqual(w.demo.session, w.lab.live)

    def test_repeat_archive_and_return(self):
        w = self.w
        self.launch("ok", "spp")
        self.read()
        first = w.demo.session
        self.click("scan")
        self.assertIn("read", w.sheet.actions)
        self.click("close")
        self.assertEqual(w.lab.live, first)
        self.click("scan")
        self.read()
        last = w.demo.session
        self.assertNotEqual(first, last)
        self.click("nav:history")
        self.click("open:" + first)
        self.assertEqual(w.active.session_id, first)
        self.assertTrue(w.archive)
        self.click("connection")
        self.click("returnLive")
        self.assertEqual(w.active.session_id, last)
        self.assertFalse(w.archive)
        self.click("connection")
        self.click("connect")
        self.assertIsNone(w.lab.live)
        self.assertIsNone(w.lab.verified)

    def test_device_labels_are_visible(self):
        w = self.w
        self.launch("repair", "spp")
        for expected in (
            ("Устройство", "Подключение", "Сценарий"),
            ("Адаптер", "Устройство", "Протокол", "Автомобиль"),
        ):
            fields = {v.value: v for v in w.sheet.findChildren(Ink)}
            for name in expected:
                self.assertTrue(fields[name].isVisible())
                self.assertGreaterEqual(fields[name].width(), measure(name, 13))
            self.assertEqual(w.sheet.area.verticalScrollBar().maximum(), 0)
            if "read" in w.sheet.actions:
                self.read()
                self.click("connection")

    def test_privacy_is_separate_from_consent(self):
        w = self.w
        w.navigate("settings")
        w.active.findChild(W.QComboBox, "prefMethod").setCurrentIndex(2)
        self.click("privacyPref")
        w.settings.setValue("theme", "Дневная")
        w.close()
        self.w = w = self.open()
        self.assertEqual((w.method, w.private, w.theme), ("ble", True, THEMES[0]))
        self.assertIsNone(w.lab.verified)
        w.wizard()
        self.assertEqual(w.sheet.endpoint.method, "ble")
        self.click("verify")
        self.step()
        self.read()
        self.assertEqual(w.demo.binding, "private")
        self.assertFalse(w.demo.suffix)
        self.assertFalse(w.demo.profile)
        self.click("scan")
        w.sheet.findChild(W.QCheckBox, "private").click()
        self.read()
        self.assertEqual(w.demo.profile, "logan")
        self.assertTrue(w.private)
        self.click("scan")
        self.assertTrue(w.sheet.findChild(W.QCheckBox, "private").isChecked())
        self.click("close")
        w.navigate("settings")
        w.active.findChild(W.QComboBox, "prefMethod").setCurrentIndex(0)
        self.assertIsNone(w.lab.verified)
        self.assertIsNone(w.lab.live)

    def test_identification_only_for_exact_record(self):
        w = self.w
        w.example("fresh")
        name = w.sheet.findChild(W.QLineEdit, "name")
        name.setText("   ")
        self.click("save")
        self.assertIsNotNone(w.sheet)
        name.setText("А" * 45)
        self.click("save")
        self.assertEqual(w.demo.name, "А" * 45)
        w.example("fresh")
        self.assertIsNone(w.sheet)
        self.assertEqual(w.demo.name, "А" * 45)
        for case in ("missing", "conflict"):
            w.example(case)
            sid = w.demo.session
            self.click("assign")
            w.sheet.findChild(W.QComboBox, "assignCar").setCurrentIndex(2)
            self.click("save")
            self.assertEqual(w.lab.records[sid].binding, "manual")
            self.assertEqual(w.demo.name, "Lada Kalina")
            self.assertFalse(w.demo.suffix)
            w.example(case)
            self.assertFalse(w.demo.linked)
            self.assertNotEqual(w.demo.session, sid)

    def test_disconnect_is_not_empty_codes_or_a_freeze_frame(self):
        w = self.w
        w.example("partial")
        d = w.demo
        self.assertEqual([a.code for a in d.issues], ["P0301"])
        self.assertFalse(d.issues[0].freeze)
        self.assertTrue(w.archive)
        self.assertEqual(
            [i for i in range(601) if d.sample(i, 0) is None], list(range(300, 314))
        )
        self.click("issue:P0301")
        self.assertIn("прервалась", w.sheet.body.text())
        w.sheet.reject()
        self.click("firstMetric")
        self.assertIn("Нет данных", w.active.caption.text())
        self.assertEqual(w.active.chart.values[30:32], [None, None])
        self.assertEqual(len(w.active.chart.parts), 4)
        w.navigate("reports")
        self.assertTrue(
            any(
                "не прочитаны" in item.text()
                for item in w.active.findChildren(W.QLabel)
            )
        )

    def test_reset_does_not_touch_owner_or_files(self):
        self.scan("kalina")
        self.load.reset_mock()
        before = self.log.read_bytes()
        export = self.dir / "report.html"
        export.write_bytes(b"keep")
        w = self.w
        w.example("fresh")
        self.click("save")
        current = w.demo
        w.navigate("settings")
        self.click("resetConfirm")
        self.click("cancel")
        self.assertEqual(w.lab.records[current.session], current)
        self.click("resetConfirm")
        self.click("doReset")
        self.assertNotIn(current.session, w.lab.records)
        self.assertIsNone(w.lab.new_car)
        self.assertEqual(w.demo.kind, "log")
        self.assertEqual(before, self.log.read_bytes())
        self.assertEqual(export.read_bytes(), b"keep")

    def test_help_reminders_and_environment(self):
        w = self.w
        self.click("help")
        self.click("disconnect")
        self.assertTrue(w.in_demo)
        self.assertIsNone(w.demo)
        self.click("demo")
        self.click("case:ok")
        live = w.lab.live
        self.click("bell")
        self.click("notify")
        self.assertIn("780 км", w.sheet.body.text())
        self.click("care")
        self.assertEqual(w.page, "care")
        self.assertEqual(w.lab.live, live)
        w.navigate("settings")
        self.click("system")
        for _ in range(100):
            if "SQLite" in w.sheet.body.text():
                break
            QTest.qWait(20)
        self.assertIn("SQLite", w.sheet.body.text())
        self.assertIn("Порты не запрашивались", w.sheet.body.text())
        self.click("done")
        with patch("garage_qt.preferences.summary", side_effect=OSError):
            self.click("system")
            C.QThreadPool.globalInstance().waitForDone(3000)
            flush()
            self.assertIn("не завершена", w.sheet.body.text())

    def test_keyboard_and_small_dialog(self):
        w = self.w
        w.resize(911, 512)
        w.wizard()
        flush()
        self.assertGreater(w.sheet.area.verticalScrollBar().maximum(), 0)
        b = w.sheet.actions["verify"]
        b.setFocus()
        flush()
        QTest.keyClick(b, C.Qt.Key_Return)
        self.step()
        focus = w.sheet
        QTest.keyClick(focus, C.Qt.Key_Escape)
        flush()
        self.assertIsNone(w.sheet)
        self.assertFalse(w.lab.records)
