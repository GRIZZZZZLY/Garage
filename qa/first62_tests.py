"""Garage 6.2 · настоящее окно Qt с подменным драйвером и изолированной историей."""

import os
from threading import Event
from unittest.mock import patch
from qa.first_tests import C, W, ROOT, WizardCase, QTest, flush, texts
from test_adapter61 import Wire
from test_basic import responses, START, READS
from garage import history, service
from garage_qt.demo_data import build, EXAMPLES
from garage_qt.widgets import Ink


class First62(WizardCase):
    def setUp(self):
        super().setUp()
        self.w.adapter_model = True
        self.w.set_mode(False)
        self.w.resize(1366, 768)
        self.dev = Wire()
        responses(self.dev)
        self.driver.device.return_value = self.dev
        self.copy = self.enterContext(patch("garage_qt.log_preview.clipboard"))
        self.settle()

    def capture(self, key, widget=None):
        self.settle()
        if os.getenv("GARAGE62_SHOTS"):
            obj = widget or self.w
            (ROOT / "tmp" / "garage-ui" / "62").mkdir(parents=True, exist_ok=True)
            shot = obj.grab()
            self.assertTrue(shot.save(str(ROOT / "qa" / ("6.2-" + key + ".png"))))
            self.assertTrue(
                shot.scaledToWidth(
                    min(860, shot.width()), C.Qt.SmoothTransformation
                ).save(str(ROOT / "tmp" / "garage-ui" / "62" / (key + ".png")))
            )

    def prepared(self, kind="clean"):
        data, _ = build(kind)
        self.dev.responses["0100"] = "\r".join(data["support"]).encode()
        self.dev.responses.update(
            {
                row["request"]: "\r".join(row["reply"]).encode()
                for row in data["responses"]
            }
        )

    def test_G62_01_home(self):
        w = self.w
        self.assertIsNone(w.selection.sid)
        self.assertEqual(w.active.hero.accessibleName(), "Проверим ваш автомобиль")
        values = texts(w.active) + " ".join(
            x.accessibleName() for x in w.active.findChildren(Ink)
        )
        for word in ("Renault", "Kalina", "об/мин", "COM12"):
            self.assertNotIn(word, values)
        self.capture("home")
        self.click("homeCare")
        self.settle()
        self.assertIn("Добавьте автомобиль", texts(w.active))
        self.assertFalse(self.log.exists())

    def test_G62_02_passive(self):
        self.click("primary")
        d = self.w.adapter
        self.assertFalse(d.remember.isChecked())
        QTest.keyClick(d, C.Qt.Key_Escape)
        self.w.set_mode(True)
        self.w.set_mode(False)
        self.settle()
        self.load.assert_not_called()
        self.assertFalse(self.dev.bytes)

    def test_G62_03_consents(self):
        w = self.w
        d = self.probe()
        self.assertEqual(self.dev.bytes, [b"ATI\r"])
        d.remember.setChecked(True)
        with patch("garage_qt.adapter.confirm", side_effect=[False, False]) as p:
            d.basic.click()
            self.assertEqual(p.call_count, 2)
        self.assertEqual(self.dev.bytes, [b"ATI\r"])
        self.assertFalse(d.remember.isChecked())
        d.basic.click()
        self.wait(lambda: w.adapter is None)
        self.settle()
        self.assertEqual(
            self.dev.bytes,
            [s.encode() + b"\r" for s in ("ATI", *START, *READS, "ATPC")],
        )
        self.assertEqual(self.dev.closed, 2)

    def test_G62_11_codes_and_gaps(self):
        self.w.example("gap")
        w = self.w
        body = texts(w.active)
        for word in ("Получена часть данных", "P0301", "5 из 6", "неполная"):
            self.assertIn(word, body)
        self.capture("partial")
        self.click("nextAction")
        self.assertIn("7E9 · Ожидающие", texts(w.sheet))
        QTest.keyClick(w.sheet, C.Qt.Key_Escape)
        self.assertIsNone(w.sheet)
        self.assertFalse(self.dev.bytes)

    def test_G62_12_only_adapter(self):
        d = self.probe()
        self.dev.responses["0100"] = b"UNABLE TO CONNECT"
        d.basic.click()
        self.wait(lambda: not d.busy)
        self.assertIn("Ответ автомобиля не подтверждён", d.steps.text())
        self.assertEqual(self.dev.bytes[-1], b"0100\r")
        self.assertIsNone(self.w.selection.sid)
        self.assertTrue(d.log_button.isVisible())
        self.capture("disconnected", d)
        d.log_button.click()
        self.settle()
        self.assertIn("0100", self.w.sheet.payload.text)
        self.w.sheet.reject()
        flush()
        d.reject()

    def test_G62_13_device_absent(self):
        self.driver.ports.return_value = []
        self.w.open_usb()
        d = self.w.adapter
        d.scan()
        self.wait(lambda: not d.busy)
        self.assertIn("Не удалось подключиться", d.steps.text())
        self.assertFalse(d.probe_button.isEnabled())
        d.log_button.click()
        self.settle()
        self.assertIn("Порт не открывался", self.w.sheet.payload.text)
        self.w.sheet.reject()
        flush()
        d.reject()
        self.assertFalse(self.dev.bytes or self.dev.opened)

    def test_G62_14_setup(self):
        d = self.probe()
        self.dev.responses["ATH1"] = b"?"
        d.basic.click()
        self.wait(lambda: not d.busy)
        self.assertIn("настройк", d.result.toPlainText())
        self.assertEqual(self.dev.bytes[-1], b"ATH1\r")
        self.assertNotIn(b"0100\r", self.dev.bytes)
        self.assertIsNone(self.w.selection.sid)
        d.reject()

    def test_G62_15_lost(self):
        self.dev.responses["07"] = OSError("model")
        r = self.poll()
        self.assertEqual(r.status, "error")
        self.assertIn("P0301", texts(self.w.active))
        self.assertIn("Получена часть данных", texts(self.w.active))
        self.assertEqual(self.dev.bytes[-1], b"07\r")
        self.assertEqual(self.dev.closed, 2)

    def test_G62_16_stop(self):
        prior = self.poll()
        d = self.probe()
        pending, release = Event(), Event()

        def pause():
            if self.dev.sent[-1] == "07":
                pending.set()
                release.wait(3)

        self.dev.on_read = pause
        d.basic.click()
        try:
            self.assertTrue(pending.wait(2))
            self.assertTrue(d.progress.isVisible())
            self.assertEqual((d.progress.minimum(), d.progress.maximum()), (0, 0))
            d.stop_button.click()
        finally:
            release.set()
        self.wait(lambda: not d.busy)
        self.assertIsNone(self.w.selection.sid)
        self.assertIn("остановлена", d.result.toPlainText())
        self.assertTrue(d.partial_button.isVisible())
        d.partial_button.click()
        self.settle()
        self.assertNotEqual(self.w.selection.sid, prior.session_id)
        self.assertIn("Проверка остановлена", texts(self.w.active))
        self.assertIn("P0301", texts(self.w.active))
        self.assertEqual(self.dev.bytes[-1], b"07\r")

    def first(self):
        self.prepared()
        r = self.poll()
        w = self.w
        self.assertIn("В прочитанных группах кодов нет", texts(w.active))
        self.capture("success")
        self.click("firstAction")
        self.settle()
        d = w.sheet
        for key, value in dict(
            name="Мой Logan",
            make="Renault",
            model="Logan II",
            year="2018",
            km="84701",
            engine="1.6",
        ).items():
            d.findChild(W.QLineEdit, key).setText(value)
        d.findChild(W.QPlainTextEdit, "memo").setPlainText(
            "Первая проверка после обслуживания"
        )
        self.capture("first-record", d)
        self.click("saveFirst")
        self.wait(lambda: w.sheet is None)
        self.settle()
        self.assertEqual(w.selection.sid, r.session_id)
        return history.catalog()[1][0]

    def test_G62_19_create(self):
        r = self.first()
        cards, rows = history.catalog()
        self.assertEqual((len(cards), len(rows), r.km), (1, 1, 84701))
        self.assertEqual(cards[r.vehicle_id].make, "Renault")
        self.assertIn("Первая проверка", r.memo)
        self.assertIn("Открыть в истории", texts(self.w.active))
        self.assertEqual(self.dev.closed, 2)
        self.click("nextAction")
        self.settle()
        self.assertEqual(self.w.page, "history")
        self.assertEqual(self.w.selection.sid, r.session_id)

    def test_G62_25_service(self):
        r = self.first()
        self.click("serviceFirst")
        self.settle()
        self.assertEqual(self.w.target_car, r.vehicle_id)
        self.assertFalse(service.Book().entries(r.vehicle_id))
        self.click("newJob")
        sheet = self.w.sheet
        sheet.findChild(W.QLineEdit, "title").setText("Проверка уровня масла")
        sheet.findChild(W.QLineEdit, "km").setText("84600")
        sheet.findChild(W.QLineEdit, "interval").setText("2000")
        self.click("save")
        self.settle()
        self.assertEqual(len(service.Book().entries(r.vehicle_id)), 1)
        self.capture("service")
        self.w.open_session(r.session_id)
        self.settle()
        self.click("skipService")
        self.assertEqual(len(service.Book().entries(r.vehicle_id)), 1)
        self.assertEqual(self.dev.closed, 2)

    def test_G62_32_preview(self):
        self.prepared("gap")
        self.poll()
        before = list(self.dev.bytes)
        self.click("aiLog")
        self.settle()
        d = self.w.sheet
        self.assertIn("P0301", d.preview.toPlainText())
        d.copy_all.click()
        self.copy.assert_called_once_with(d.preview.toPlainText())
        self.assertEqual(before, self.dev.bytes)

    def test_G62_33_modes(self):
        w = self.w
        w.example("saved")
        sid = w.selection.sid, w.demo.session, w.demo.vehicle_id
        self.capture("errors")
        for expert in (True, False):
            w.set_mode(expert)
            self.settle()
            self.assertEqual(
                (w.selection.sid, w.active.session_id, w.demo.vehicle_id), sid
            )
            if expert:
                self.capture("expert")
        self.assertIn("Стоп-кадр P0301", texts(w.active))
        self.assertFalse(self.dev.bytes)

    def test_G62_34_reopen(self):
        r = self.poll()
        before = list(self.dev.bytes)
        self.w.navigate("home")
        self.settle()
        self.assertIn("Последняя сохранённая проверка · USB", texts(self.w.active))
        self.click("last")
        self.settle()
        self.w.report_options[r.session_id] = (True, False, False)
        self.click("shortPdf")
        self.settle()
        notes = self.w.active.findChild(W.QAbstractButton, "incNotes")
        self.assertTrue(notes.isChecked() and not notes.isVisible())
        browser = self.w.active.findChild(W.QTextBrowser, "report")
        self.assertIn("Результат диагностики автомобиля", browser.toPlainText())
        self.click("report:shop")
        self.assertTrue(notes.isVisible() and notes.isChecked())
        self.assertIn("Для сервиса", browser.toPlainText())
        self.click("backToCheck")
        self.settle()
        self.assertEqual(self.w.active.session_id, r.session_id)
        self.assertEqual(self.dev.bytes, before)

    def test_G62_37_private(self):
        self.w.private = True
        d = self.probe()
        self.assertFalse(d.remember.isEnabled() and d.remember.isVisible())
        d.basic.click()
        self.wait(lambda: self.w.adapter is None)
        self.settle()
        self.assertIsNone(self.w.active.findChild(W.QAbstractButton, "firstAction"))
        self.assertFalse(any(x.startswith(b"09") for x in self.dev.bytes))
        self.assertIsNone(history.catalog()[1][0].vehicle_id)

    def test_G62_39_scale(self):
        w = self.w
        w.example("gap")
        sid = w.demo.session
        for width, height in (
            (1366, 768),
            (1600, 900),
            (1920, 1080),
            (900, 600),
            (390, 760),
            (360, 700),
        ):
            w.resize(width, height)
            flush()
            for expert in (True, False):
                w.set_mode(expert)
                self.settle()
                self.assertEqual(w.active.session_id, sid)
                self.assertIsNone(w.adapter)
                self.assertLessEqual(
                    w.scroll.horizontalScrollBar().maximum(), 1, (width, expert)
                )
                if not expert:
                    btn = w.active.findChild(W.QAbstractButton, "nextAction")
                    self.assertTrue(btn.isVisible())
                    self.assertLessEqual(btn.width(), btn.parentWidget().width())
                    self.assertIn("P0301", texts(w.active))
                    if width == 900:
                        self.assertGreater(w.scroll.verticalScrollBar().maximum(), 0)
                        self.capture("narrow")
        btn.setFocus()
        QTest.keyClick(btn, C.Qt.Key_Return)
        flush()
        self.assertIsNotNone(w.sheet)
        QTest.keyClick(w.sheet, C.Qt.Key_Tab)
        self.assertIsNotNone(w.sheet.focusWidget())
        QTest.keyClick(w.sheet, C.Qt.Key_Escape)
        self.assertIsNone(w.sheet)
        self.load.assert_not_called()

    def test_long_name_and_existing_card(self):
        self.prepared()
        w = self.w
        w.resize(390, 720)
        flush()
        key = history.save_card(
            name="Длинное название машины владельца для поездок", km=12000
        )
        r = self.poll()
        self.click("firstAction")
        self.settle()
        dlg = w.sheet
        select = dlg.findChild(W.QComboBox, "firstCar")
        select.setCurrentIndex(select.findData(key))
        km = dlg.findChild(W.QLineEdit, "km")
        km.setText("100")
        self.click("saveFirst")
        self.settle()
        self.assertIs(w.sheet, dlg)
        self.assertIn("противоречит", texts(dlg))
        self.assertIsNone(history.catalog()[1][0].vehicle_id)
        km.setText("12001")
        self.click("saveFirst")
        self.wait(lambda: w.sheet is None)
        self.settle()
        self.assertEqual((w.selection.sid, w.selection.vehicle), (r.session_id, key))
        self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0)
        self.assertIn("Длинное название", texts(w.active))
        self.assertEqual(self.dev.closed, 2)

    def test_D62_examples(self):
        w = self.w
        for key in EXAMPLES:
            with self.subTest(key=key):
                w.example(key)
                self.settle()
                if key == "setup":
                    self.assertIn("Настройка", w.sheet.windowTitle())
                    w.sheet.reject()
                    flush()
                    continue
                self.assertEqual(w.demo.kind, key)
                self.assertEqual(w.active.session_id, w.demo.session)
                if key == "manual":
                    self.assertFalse(w.demo.vehicle_id)
                    w.lab.bind(w.demo.session, "demo-kalina")
                    self.assertEqual(
                        w.lab.check(w.demo.session).vehicle_id, "demo-kalina"
                    )
                if key == "many":
                    self.assertEqual(len(w.demo.issues), 32)
        self.assertFalse(self.log.exists())
        self.load.assert_not_called()
