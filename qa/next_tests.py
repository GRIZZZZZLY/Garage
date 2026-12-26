"""Приёмка Garage 2.0.1–2.4 в изолированном окне."""

from unittest.mock import patch
from qa.qt_tests import C, W, QTest, flush
from garage import history
from garage_qt.design import THEMES
from garage_qt.history_view import HistoryRow
from garage_qt.plots import scale, tick_text
from garage_qt.shell import PAGES, source
from qa.offline import install
from qa.overview_tests import WindowCase
from qa.release_views import scene, click


def setUpModule():
    install()


class Garage24(WindowCase):
    def size(self, x, y):
        self.w.resize(x, y)
        flush()
        QTest.qWait(25)
        flush()

    def control(self, kind, key):
        root = self.w.sheet or self.w.active
        item = root.findChild(kind, key)
        self.assertIsNotNone(item, key)
        return item

    def choose(self, key, value):
        ctrl = self.control(W.QComboBox, key)
        self.assertGreaterEqual(ctrl.findData(value), 0)
        ctrl.setCurrentIndex(ctrl.findData(value))
        flush()

    def test_theme_fallback_and_preferences(self):
        w = self.w
        self.assertEqual([x.name for x in THEMES], ["Гараж"])
        self.assertIsNone(w.findChild(W.QAbstractButton, "themeQuick"))
        w.navigate("settings")
        self.assertFalse(
            any(
                b.objectName().startswith("theme:")
                for b in w.active.findChildren(W.QAbstractButton)
            )
        )
        self.choose("uiScale", "125")
        click(w, "privacyPref")
        click(w, "density")
        w.settings.setValue("theme", "Ночная трасса")
        w.settings.setValue("other", "keep")
        w.close()
        reopened = self.open()
        self.assertTrue(reopened.dense and reopened.private)
        self.assertEqual(reopened.theme, THEMES[0])
        self.assertEqual(reopened.settings.value("uiScale"), "125")
        self.assertEqual(reopened.settings.value("other"), "keep")
        self.load.assert_not_called()

    def test_source_and_usb_without_probe(self):
        w = self.w
        self.assertEqual(source(w)[0], "Нет подключения")
        w.navigate("diag")
        self.assertEqual(source(w)[0], "Нет подключения")
        w.library("diag")
        self.assertEqual(source(w)[0], "Учебные данные")
        self.size(390, 844)
        w.navigate("settings")
        click(w, "settingsUsb")
        adapter = w.adapter
        self.assertFalse(w.in_demo)
        self.assertIsNone(adapter.selection())
        self.assertFalse(adapter.probe_button.isEnabled() or adapter.basic.isEnabled())
        self.assertEqual(
            adapter.findChild(W.QScrollArea).horizontalScrollBar().maximum(), 0
        )
        adapter.reject()
        scene(w, "home")
        self.assertIn("Демо", source(w)[0])
        w.open_demo_record("past-2")
        self.assertIn("Архив", source(w)[0])
        w.navigate("settings")
        self.assertFalse(self.control(W.QAbstractButton, "settingsUsb").isEnabled())
        self.load.assert_not_called()

    def test_resizing_keeps_library_fields(self):
        w = self.w
        for key in PAGES:
            self.size(1280, 790)
            (
                w.library
                if key in ("diag", "monitor", "care", "fw", "reports", "tune")
                else w.navigate
            )(key)
            flush()
            if key == "care":
                w.active.km.setText("84620")
            self.size(390, 844)
            self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0, key)
            self.assertLessEqual(
                w.scroll.widget().minimumSizeHint().width(), w.scroll.width(), key
            )
            if key == "care":
                self.assertEqual(w.active.km.text(), "84620")
        self.load.assert_not_called()

    def test_draft_and_undo_by_session(self):
        w = self.w
        scene(w, "answer")
        sid = w.demo.session
        field = self.control(W.QLineEdit, "chat")
        field.setText("Почему изменились обороты?")
        self.size(911, 512)
        self.assertEqual(
            self.control(W.QLineEdit, "chat").text(), "Почему изменились обороты?"
        )
        click(w, "clearChat")
        self.assertFalse(w.chats[sid])
        self.size(390, 844)
        click(w, "undoChat")
        self.assertIn("P0301", self.control(W.QPlainTextEdit, "dialogue").toPlainText())
        ctx = self.control(W.QComboBox, "context")
        other = next(
            ctx.itemData(i) for i in range(ctx.count()) if ctx.itemData(i) != sid
        )
        self.choose("context", other)
        self.assertFalse(self.control(W.QLineEdit, "chat").text())
        self.choose("context", sid)
        self.assertTrue(self.control(W.QLineEdit, "chat").text())
        w.reset_demo()
        self.assertNotIn(sid, w.questions)
        self.assertFalse(w.chats)

    def test_reports_private_by_default(self):
        w = self.w
        scene(w, "owner")
        sid = w.active.session_id
        for key in ("incNotes", "incService"):
            click(w, key)
        self.size(911, 512)
        self.assertIn("Замена масла", w.active.html)
        self.assertLess(
            self.control(W.QAbstractButton, "pdf").mapTo(w.active, C.QPoint()).y(),
            self.control(W.QTextBrowser, "report").mapTo(w.active, C.QPoint()).y(),
        )
        ctrl = self.control(W.QComboBox, "reportSelect")
        other = next(
            ctrl.itemData(i) for i in range(ctrl.count()) if ctrl.itemData(i) != sid
        )
        self.choose("reportSelect", other)
        for key in ("incNotes", "incService"):
            self.assertFalse(self.control(W.QAbstractButton, key).isChecked())
        self.choose("reportSelect", sid)
        for key in ("incNotes", "incService"):
            self.assertTrue(self.control(W.QAbstractButton, key).isChecked())
        self.assertIn("Замена масла", w.active.html)

    def test_compact_chart_and_playback(self):
        w = self.w
        self.size(911, 512)
        scene(w, "monitor")
        page = w.active
        self.assertLess(page.chart.mapTo(w, C.QPoint(0, page.chart.height())).y(), 512)
        self.assertNotIn(0, page.chart.ticks)
        click(w, "includeZero")
        self.assertIn(0, page.chart.ticks)
        self.choose("primary", 3)
        self.assertEqual(w.active.chart.metric_index, 3)
        click(w, "play")
        self.assertEqual(
            self.control(W.QAbstractButton, "play").accessibleName(), "Пауза"
        )
        click(w, "play")
        self.assertEqual(
            self.control(W.QAbstractButton, "play").accessibleName(), "Пуск"
        )
        click(w, "enlarge")
        self.assertGreater(w.active.chart.height(), 181)
        self.size(390, 844)
        self.assertLessEqual(len(w.active.chart.getAxis("bottom")._tickLevels[0]), 5)
        self.assertEqual(w.active.timeline.position, 300)
        self.assertFalse(w.active.timer.isActive())

    def test_scales(self):
        for values in ((13.97, 14.01), (-2.51, -1.2), (14.2, 14.2), (-2, 3)):
            ticks = scale(values, False, divisions=4)
            self.assertLessEqual(ticks[0], min(values))
            self.assertGreaterEqual(ticks[-1], max(values))
            self.assertEqual(len(ticks), len(set(map(tick_text, ticks))))
            self.assertIn(0, scale(values, True))
        self.assertEqual(tick_text(14.05), "14,05")

    def test_history_filters_and_pair(self):
        w = self.w
        scene(w, "history")
        self.choose("filter", "demo-kalina")
        self.assertEqual(w.active.count.text(), "2 из 5")
        self.choose("historyStatus", "codes")
        self.assertTrue(all(b.item.codes for b in w.active.findChildren(HistoryRow)))
        click(w, "clearHistoryFilter")
        self.choose("historyStatus", "clean")
        self.assertTrue(w.active.results)
        self.assertTrue(all(r.result.clean for r in w.active.results))
        click(w, "clearHistoryFilter")
        self.choose("filter", "demo-logan")
        click(w, "compareHistory")
        click(w, "comparePair")
        earlier = self.control(W.QComboBox, "before").currentData()
        later, (old, address) = next(iter(w.pairs.items()))
        self.assertEqual(old, earlier)
        self.assertTrue(
            history.compatible(w.lab.check(old), w.lab.check(later), address)
        )
        self.assertEqual(w.lab.check(old).vehicle_id, "demo-logan")

    def test_calendar_and_footer(self):
        w = self.w
        self.size(390, 740)
        scene(w, "new-job")
        dlg = w.sheet
        day = self.control(W.QDateEdit, "day")
        self.assertEqual(day.displayFormat(), "dd.MM.yyyy")
        self.assertTrue(day.calendarPopup())
        self.assertTrue(self.control(W.QPlainTextEdit, "note").tabChangesFocus())
        save = dlg.actions["save"]
        focus = dlg.x_button.nextInFocusChain()
        order = []
        while focus is not dlg.x_button and len(order) < 150:
            order.append(focus.objectName())
            focus = focus.nextInFocusChain()
        self.assertLess(order.index("title"), order.index("note"))
        self.assertLess(order.index("note"), order.index("save"))
        original = save.mapTo(dlg, C.QPoint())
        bar = dlg.area.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(bar.maximum())
        flush()
        self.assertEqual(original, save.mapTo(dlg, C.QPoint()))
        self.assertLessEqual(original.y() + save.height(), dlg.height())
        self.control(W.QLineEdit, "title").setText("Осмотр")
        click(w, "byDate")
        due = self.control(W.QDateEdit, "due")
        due.setDate(day.date())
        click(w, "save")
        self.assertIs(w.sheet, dlg)
        next_day = day.date().addDays(1)
        due.setDate(next_day)
        click(w, "save")
        self.assertIsNone(w.sheet)
        jobs = w.lab.book.entries(w.demo.vehicle_id)
        self.assertEqual(jobs[max(jobs)].next_day, next_day.toString(C.Qt.ISODate))
        self.choose("spendingPeriod", "month")
        self.assertEqual(w.spending_period, "month")

    def test_copy_only_selected_block(self):
        w = self.w
        scene(w, "log")
        with patch.object(W.QApplication, "clipboard") as cb:
            click(w, "copyAnswers")
            content = cb.return_value.setText.call_args.args[0]
            self.assertIn(w.active.block.address, content)
            self.assertIn("010C", content)
            self.assertNotIn("7E9", content)
        self.load.assert_not_called()

    def test_configuration_preview(self):
        w = self.w
        self.size(390, 844)
        scene(w, "config")
        click(w, "setting:trip")
        self.assertIn("1", self.control(W.QLabel, "pendingCount").text())
        click(w, "preview")
        self.assertIsNotNone(w.sheet)
        w.sheet.reject()
        click(w, "discard")
        self.assertFalse(self.control(W.QAbstractButton, "preview").isEnabled())
