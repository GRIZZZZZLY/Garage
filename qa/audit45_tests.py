"""Регрессии аудита 4.0. Только программная модель и временный журнал."""

from unittest.mock import patch

from qa.first_tests import WizardCase, texts
from qa.qt_tests import C, G, W, QTest, flush
from qa.review_tests import choose
from garage import brief, review, review_store
from garage.usb import UsbError
from garage_qt.telemetry import TracePlot, example, view


class Audit45(WizardCase):
    def go(self, page):
        self.w.navigate(page)
        self.settle()
        return self.w.active

    def analyse(self):
        self.click("analyse")
        self.settle()
        return self.w.sheet

    def test_return_without_selection(self):
        self.partial()
        first = self.poll()
        last = self.poll()
        self.w.close()
        self.w = self.open()
        self.settle()
        sent = self.dev.sent.copy()
        for page, key in (
            ("reports", "reportSelect"),
            ("assistant", "context"),
            ("fw", "fwSelect"),
        ):
            root = self.go(page)
            pick = root.findChild(W.QComboBox, "sessionChoice")
            self.assertEqual(pick.count(), 2)
            self.assertNotEqual(pick.itemText(0), pick.itemText(1))
            self.assertIn(f"№ {last.session_id}", pick.itemText(0))
            choose(pick, first.session_id)
            self.click("openSelection")
            self.settle()
            current = self.w.active.findChild(W.QComboBox, key)
            self.assertEqual(current.currentData(), first.session_id)
            self.assertIsNone(self.w.selection.sid)
            if page == "reports":
                doc = self.w.active.findChild(W.QTextEdit, "report").toPlainText()
                self.assertIn("P0420", doc)
                self.assertIn("Проверка неполная", doc)
        self.assertEqual(sent, self.dev.sent)

    def test_save_edit_close_and_reopen(self):
        item = self.poll()
        d = self.analyse()
        choose(d.goal, "symptom")
        choose(d.symptom, "idle")
        d.save.click()
        self.assertIn("Условия сохранены", d.status.text())
        choose(d.symptom, "fuel")
        self.assertIn("несохранённые", d.status.text())
        self.assertNotIn(" · записано ", d.preview.text())
        self.assertEqual(review_store.load(item).symptom, "idle")
        QTest.keyClick(d, C.Qt.Key_Escape)
        flush()
        self.assertTrue(d.cancel.isVisible())
        d.cancel.click()
        self.assertTrue(d.symptom.isEnabled())
        self.assertEqual(d.symptom.currentData(), "fuel")
        d.reject()
        with patch("garage.review_store.save", side_effect=UsbError("Нет доступа")):
            d.save.click()
        self.assertIs(self.w.sheet, d)
        self.assertIn("Нет доступа", d.status.text())
        d.save.click()
        self.settle()
        self.assertIsNone(self.w.sheet)
        self.assertEqual(review_store.load(item).symptom, "fuel")
        d = self.analyse()
        choose(d.symptom, "start")
        d.reject()
        d.discard.click()
        self.settle()
        self.assertEqual(review_store.load(item).symptom, "fuel")
        report = self.go("reports").findChild(W.QTextEdit, "report").toPlainText()
        self.assertIn("Вырос расход", report)
        self.assertNotIn("Трудный запуск", report)

    def test_symptom_focus_and_small_window(self):
        self.w.resize(911, 512)
        self.w.enter_demo("logan")
        self.go("diag")
        d = self.analyse()
        choose(d.goal, "symptom")
        d.symptom.setFocus()
        for key in review.SYMPTOMS:
            QTest.keyClick(d.symptom, C.Qt.Key_Down)
            flush()
            self.assertEqual(d.symptom.currentData(), key)
            self.assertIs(d.focusWidget(), d.symptom)
            self.assertFalse(d.symptom.visibleRegion().isEmpty())
            self.assertGreaterEqual(
                d.symptom.mapTo(d.area.viewport(), C.QPoint()).y(), 0
            )
        d.reject()
        d.discard.click()
        self.w.resize(360, 576)
        self.settle()
        d = self.analyse()
        for section in d.sections:
            choose(d.pages, section)
            self.assertTrue(d.sections[section].isVisible())
            self.assertEqual(d.area.horizontalScrollBar().maximum(), 0)
        self.load.assert_not_called()

    def test_read_only_examples_and_error_recovery(self):
        self.w.enter_demo("logan")
        self.go("diag")
        d = self.analyse()
        choose(d.scene, "sensors")
        self.assertFalse(d.save.isVisible())
        d.bounds[0].setValue(d.bounds[1].value())
        d.bounds[1].setValue(0)
        self.assertFalse(d.pdf.isEnabled())
        self.assertFalse(d.html)
        self.assertTrue(d.status.text())
        d.bounds[0].setValue(0)
        d.bounds[1].setValue(d.bounds[1].maximum())
        self.assertTrue(d.pdf.isEnabled())
        self.assertFalse(d.dirty)
        self.assertFalse(self.w.demo_reviews)

    def test_pair_context(self):
        self.w.enter_demo("logan")
        self.go("history")
        self.click("compareHistory")
        self.click("comparePair")
        d = self.w.sheet
        message = "Уточните прогрев и режим двигателя в обеих записях"
        self.assertEqual(texts(d).count(message), 1)
        old = d.findChild(W.QComboBox, "before").currentData()
        self.click("pairConditions")
        self.settle()
        d = self.w.sheet
        self.assertEqual(d.current, "compare")
        self.assertEqual(d.prior.currentData(), old)
        self.assertIn(message, d.out.text())
        for ctrl, key in (
            (d.first_mode, "idle"),
            (d.first_phase, "warm"),
            (d.mode, "idle"),
            (d.phase, "warm"),
        ):
            choose(ctrl, key)
        self.assertNotIn(message, d.out.text())
        self.assertIn("P0133", d.out.text())
        d.save.click()
        self.click("close")
        self.assertFalse(self.log.exists())

    def test_no_pair_and_no_card(self):
        self.poll()
        self.go("history")
        compare = self.w.active.findChild(W.QAbstractButton, "compareHistory")
        self.assertFalse(compare.isEnabled())
        self.assertIn("две проверки", texts(self.w.active))
        self.go("care")
        self.click("addServiceCar")
        self.assertEqual(self.w.sheet.windowTitle(), "Новый автомобиль")
        self.click("close")

    def test_graph_keyboard_and_drag(self):
        view(self.w, example(), "Учебные данные")
        self.settle()
        d = self.w.sheet
        a, b = d.findChildren(TracePlot)
        for plot, unit in ((a, "об/мин"), (b, "кПа")):
            interface = G.QAccessible.queryAccessibleInterface(plot)
            self.assertIn(unit, interface.text(G.QAccessible.Text.Name))
            self.assertIn("Пропусков", plot.accessibleDescription())
        a.setFocus()
        QTest.keyClick(a, C.Qt.Key_Home)
        for _ in range(5):
            QTest.keyClick(a, C.Qt.Key_Right)
        flush()
        self.assertIn("6,25 с · Нет данных", a.accessibleDescription())
        self.assertIn("6,76 с", b.accessibleDescription())
        self.assertEqual(a.cursor_line.value(), b.cursor_line.value())
        choose(d.findChild(W.QComboBox, "dragTarget"), 1)
        center = a.getViewBox().sceneBoundingRect().center()
        start = a.mapFromScene(center + C.QPointF(90, 0))
        end = a.mapFromScene(center - C.QPointF(90, 0))
        QTest.mousePress(a.viewport(), C.Qt.LeftButton, pos=start)
        QTest.mouseMove(a.viewport(), end)
        QTest.mouseRelease(a.viewport(), C.Qt.LeftButton, pos=end)
        flush()
        low, high = [
            d.findChild(W.QDoubleSpinBox, "interval1" + i).value() for i in "01"
        ]
        self.assertLess(low, high)
        self.assertGreater(low, 0)
        self.assertEqual(a.band.getRegion(), (low, high))
        self.assertEqual(b.band.getRegion(), (low, high))
        self.assertEqual(d.findChild(W.QDoubleSpinBox, "interval00").value(), 0)
        self.load.assert_not_called()

    def test_filter_and_evidence(self):
        self.partial()
        self.poll()
        sent = self.dev.sent.copy()
        root = self.go("tune")
        search = root.findChild(W.QLineEdit, "featureSearch")
        state = root.findChild(W.QComboBox, "featureState")
        choose(state, "read")
        search.setText("7e8 обороты")
        flush()
        visible = [
            x
            for x in root.findChildren(W.QAbstractButton)
            if x.objectName().startswith("proof:") and x.isVisible()
        ]
        self.assertEqual(len(visible), 1)
        self.assertIn("7E8", visible[0].accessibleName())
        self.assertIn("PID 0C", visible[0].accessibleName())
        visible[0].click()
        flush()
        self.assertIn("Ответ 7E8", texts(root))
        search.setText("несуществующий запрос")
        flush()
        self.assertIn("Совпадений нет", texts(root))
        self.assertEqual(sent, self.dev.sent)

    def test_owner_and_service(self):
        self.partial()
        item = self.poll()
        owner = brief.report(item)
        shop = brief.report(item, True)
        label = item.result.issues[0].title
        self.assertLess(owner.index(label), owner.index("Что дальше"))
        self.assertNotIn("Обмен с блоком", owner)
        self.assertIn("Обмен с блоком", shop)
        self.assertIn("Проверка неполная", owner)
        self.assertIn("Проверка неполная", shop)
        self.go("assistant")
        self.click("ask:Каких данных не хватает?")
        self.assertIn(
            "7E9", self.w.active.findChild(W.QPlainTextEdit, "dialogue").toPlainText()
        )

    def test_explicit_pair_replaces_earlier_conditions_only(self):
        from garage_qt.review import pair_context
        from garage import review_demo
        from dataclasses import replace

        before = replace(review_demo.sample("before"), origin="demo")
        self.w.demo_reviews[before.session_id] = review.Context(
            mode="idle", phase="warm"
        )
        saved = review.Context(
            previous="other",
            first_mode="idle",
            first_phase="cold",
            mode="idle",
            phase="warm",
        )
        selected = pair_context(self.w, before, saved)
        self.assertEqual(selected.previous, before.session_id)
        self.assertEqual(selected.first_phase, "warm")
        self.assertEqual(selected.phase, "warm")
        self.assertEqual(saved.first_phase, "cold")
        self.assertIs(pair_context(self.w, before, selected), selected)

    def test_preview(self):
        root = self.go("settings")
        sample = root.findChild(W.QLabel, "scaleSample")
        self.assertIn("14px", sample.styleSheet())
        choose(root.findChild(W.QComboBox, "uiScale"), "150")
        self.assertIn("21px", sample.styleSheet())
        self.assertFalse(self.log.exists())
        self.load.assert_not_called()
