"""Повторяем замечания аудита 2.4 в окне 2.9 с временной библиотекой."""

from dataclasses import replace
from unittest.mock import patch
from qa.offline import install
from qa.overview_tests import WindowCase
from qa.qt_tests import C, G, W, QTest, flush
from qa.release_views import scene, click
from garage_qt.history_view import HistoryRow
from garage_qt.shell import diagnostic_count


def setUpModule():
    install()


class AuditWindow(WindowCase):
    def tearDown(self):
        self.load.assert_not_called()
        self.assertFalse(self.errors, self.errors)

    def control(self, key):
        obj = (self.w.sheet or self.w.active).findChild(W.QWidget, key)
        self.assertIsNotNone(obj, key)
        return obj

    def choose(self, key, value):
        box = self.control(key)
        index = box.findData(value)
        self.assertGreaterEqual(index, 0)
        box.setCurrentIndex(index)
        flush()

    def test_elapsed_and_delayed_gui(self):
        w = self.w
        with patch("garage_qt.monitor.QElapsedTimer") as clock:
            ms = clock.return_value.elapsed
            ms.return_value = 0
            scene(w, "monitor")
            self.choose("speed", 10)
            click(w, "play")
            for now in (100, 301, 490, 1275):
                ms.return_value = now
                w.active.timer.timeout.emit()
            self.assertEqual(w.active.timeline.position, 312)
            self.choose("speed", 2)
            ms.return_value = 1900
            click(w, "play")
            self.assertEqual(w.active.timeline.position, 314)
            click(w, "flow")
            ms.return_value = 6000
            w.active.timer.timeout.emit()
            self.assertTrue(all(v is not None for v in w.active.chart.samples[:5]))
            self.assertIsNone(w.active.chart.samples[5])
            self.assertFalse(w.active.code_line.isVisible())

    def test_labels_on_record_and_clip_cancel(self):
        w = self.w
        scene(w, "monitor")
        click(w, "record")
        record = self.control("record")
        self.assertEqual(record.text(), "Завершить запись")
        self.assertEqual(record.accessibleName(), record.text())
        self.assertEqual(record.symbol, "stop")
        click(w, "record")
        click(w, "play")
        click(w, "clip:0")
        w.sheet.reject()
        flush()
        self.assertFalse(w.active.timer.isActive())
        self.assertEqual(self.control("play").accessibleName(), "Пуск")
        click(w, "play")
        self.assertTrue(w.active.timer.isActive())

    def test_dock_and_statistics(self):
        w = self.w
        w.resize(911, 512)
        scene(w, "overlay")
        for width, height in ((911, 512), (390, 844), (360, 600)):
            w.resize(width, height)
            flush()
            w.active.chart.hovered.emit(300)
            self.assertIn("км/ч", w.active.chart.hint.toPlainText())
            self.assertIn("об/мин", self.control("overlay").hint.toPlainText())
            for _ in range(2):
                bar = w.active.chart_view.verticalScrollBar()
                for pos in (0, bar.maximum()):
                    bar.setValue(pos)
                    flush()
                    for key in ("play", "speed", "seek", "restart", "enlarge"):
                        btn = self.control(key)
                        rect = C.QRect(btn.mapTo(w, C.QPoint()), btn.size())
                        self.assertTrue(w.rect().contains(rect), (width, key, rect))
                click(w, "enlarge")
        click(w, "interval")
        self.control("seek").setValue(295)
        click(w, "interval")
        self.assertEqual(w.active.timeline.selection, (295, 300))
        info = self.control("statistics").text()
        for word in ("04:55–05:00", "Скорость", "об/мин", "Сред."):
            self.assertIn(word, info)
        click(w, "interval")
        self.assertIsNone(w.active.timeline.selection)

    def test_drag_hover_and_missing_samples(self):
        w = self.w
        scene(w, "overlay")
        c = w.active.chart
        c.hovered.emit(300)
        self.assertIn("км/ч", c.hint.toPlainText())
        self.assertIn("P0301", c.hint.toPlainText())

        def point(second):
            return c.mapFromScene(c.vb.mapViewToScene(C.QPointF(second, 1500)))

        QTest.mousePress(c.viewport(), C.Qt.LeftButton, C.Qt.ShiftModifier, point(320))
        QTest.mouseRelease(
            c.viewport(), C.Qt.LeftButton, C.Qt.ShiftModifier, point(290)
        )
        self.assertEqual(w.active.timeline.selection, (290, 320))
        self.assertEqual(c.selected, 300)
        self.assertTrue(c.region.isVisible())
        scene(w, "gap")
        w.active.chart.interval.emit(300, 313)
        self.assertIn("Пропусков 14", self.control("statistics").text())
        self.assertIn("Сред. —", self.control("statistics").text())

    def test_selected_address_keeps_keyboard(self):
        scene(self.w, "log")
        box = self.control("address")
        box.setFocus()
        QTest.keyClick(box, C.Qt.Key_Down)
        flush()
        self.assertEqual(self.w.active.block.address, "7E9")
        self.assertIs(self.w.focusWidget(), box)
        self.assertIs(self.control("address"), box)
        QTest.keyClick(box, C.Qt.Key_Up)
        self.assertEqual(self.w.active.block.address, "7E8")

    def test_two_addresses_and_prior_summary(self):
        w = self.w
        w.resize(390, 844)
        scene(w, "history")
        click(w, "compareHistory")
        box = self.control("after")
        self.assertTrue(box.currentText().startswith("7E8"))
        first = box.grab().toImage()
        self.choose("after", 1)
        self.assertTrue(box.currentText().startswith("7E9"))
        self.assertNotEqual(first, box.grab().toImage())
        click(w, "comparePair")
        self.assertIn("Кодов нет", self.control("before").currentText())
        self.assertEqual(w.pairs[w.demo.session][1], "7E9")

    def test_owner_legacy_responsive(self):
        w = self.w
        w.navigate("history")
        flush()
        click(w, "legacy")
        w.active.example()
        for width in (390, 911, 1366, 360):
            w.resize(width, 745)
            flush()
            self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0)
            save = w.active.save
            self.assertLessEqual(save.mapTo(w, C.QPoint()).x() + save.width(), width)
            self.assertIn("P0301", w.active.result.toPlainText())

    def test_all_500_records_searchable(self):
        w = self.w
        scene(w, "history")
        first = w.active.records[0]
        records = [
            replace(first, session_id=str(i), memo=f"Работа № {i}") for i in range(500)
        ]
        with patch.object(w.lab, "catalog", return_value=(w.active.cards, records)):
            w.navigate("history")
            flush()
            page = w.active
            self.assertEqual(len(page.findChildren(HistoryRow)), 12)
            self.choose("historyPage", 492)
            self.assertEqual(len(page.findChildren(HistoryRow)), 8)
            w.resize(911, 512)
            flush()
            self.assertEqual(self.control("historyPage").currentData(), 492)
            w.active.search.setText("работа № 499")
            flush()
            self.assertEqual(w.active.count.text(), "1 из 500")
            self.assertEqual(w.active.findChild(HistoryRow).item.session_id, "499")

    def test_report_and_active_car(self):
        w = self.w
        scene(w, "owner")
        sid = w.demo.session
        self.choose("reportSelect", "past-3")
        self.assertEqual(diagnostic_count(w), 0)
        hint = self.control("reportContext").text()
        self.assertIn("Lada Kalina", hint)
        self.assertIn("Logan", hint)
        self.assertNotIn("P0301", w.active.html)
        w.navigate("diag")
        self.assertEqual(w.active.session_id, sid)
        self.assertEqual(diagnostic_count(w), 2)
        w.navigate("reports")
        self.assertEqual(w.active.session_id, "past-3")
        w.navigate("diag")
        click(w, "report")
        self.assertEqual(w.active.session_id, sid)
        self.choose("reportSelect", "past-3")
        w.navigate("home")
        click(w, "report")
        self.assertEqual(w.active.session_id, sid)

    def test_assistant_to_saved_note(self):
        w = self.w
        scene(w, "assistant")
        sid = w.demo.session
        w.lab.memo(sid, "Старая заметка")
        w.navigate("assistant")
        click(w, "ask:Показания")
        click(w, "noteChat")
        note = self.control("memo")
        draft = note.toPlainText()
        self.assertTrue(draft.startswith("Старая заметка"))
        self.assertIn("7E9", draft)
        self.assertLessEqual(len(draft), 800)
        note.setPlainText("п" * 801)
        self.assertFalse(w.sheet.actions["save"].isEnabled())
        self.assertIn("801", self.control("memoCount").text())
        note.setPlainText(draft)
        click(w, "save")
        self.assertEqual(w.lab.check(sid).memo, draft)

    def test_selected_text_and_cancel(self):
        w = self.w
        scene(w, "answer")
        item = w.lab.check(w.demo.session)
        output = self.control("dialogue")
        cursor = output.textCursor()
        cursor.setPosition(0)
        cursor.setPosition(5, G.QTextCursor.KeepAnchor)
        output.setTextCursor(cursor)
        click(w, "noteChat")
        self.assertEqual(
            self.control("memo").toPlainText(), (item.memo + "\nP0301").strip()
        )
        w.sheet.reject()
        self.assertEqual(w.lab.check(item.session_id).memo, item.memo)

    def test_reminder_requires_explicit_date(self):
        scene(self.w, "new-job")
        click(self.w, "byDate")
        day, due = self.control("day"), self.control("due")
        self.assertEqual(due.text(), "Выберите дату")
        day.setDate(day.date().addDays(-10))
        self.assertEqual(due.text(), "Выберите дату")
        due.setDate(day.date().addDays(3))
        day.setDate(day.date().addDays(4))
        self.assertEqual(due.text(), "Выберите дату")

    def test_slider_units_focus_and_rounding(self):
        scene(self.w, "config")
        # У скрытого окна активация в Windows может завершиться позже показа.
        self.w.activateWindow()
        for _ in range(50):
            if self.w.isActiveWindow():
                break
            QTest.qWait(20)
        self.assertTrue(self.w.isActiveWindow())
        for key, initial in (("light", 80), ("delay", 20)):
            ctrl = self.control("setting:" + key)
            self.control("setting:trip").setFocus(C.Qt.TabFocusReason)
            flush()
            self.assertFalse(ctrl.hasFocus())
            before = ctrl.grab().toImage()
            ctrl.setFocus(C.Qt.TabFocusReason)
            flush()
            self.assertTrue(ctrl.hasFocus())
            self.assertNotEqual(before, ctrl.grab().toImage())
            iface = G.QAccessible.queryAccessibleInterface(ctrl)
            self.assertEqual(iface.valueInterface().currentValue(), initial)
            QTest.keyClick(ctrl, C.Qt.Key_Right)
            self.assertEqual(iface.valueInterface().currentValue(), initial + 5)
            ctrl.setValue(initial + 2)
            self.assertEqual(self.w.training_config["logan"].draft[key], initial)
