"""Действия этапа 04 в окнах Qt. Журнал и учебная библиотека временные."""

from garage import history, engine_log
from garage_qt.history_view import HistoryRow
from qa.offline import install
from qa.overview_tests import WindowCase
from qa.qt_tests import C, W, flush, THEMES


def setUpModule():
    install()


class HistoryCase(WindowCase):
    def field(self, name, cls=W.QLineEdit):
        item = self.w.sheet.findChild(cls, name)
        self.assertIsNotNone(item)
        return item

    def choose(self, key, value):
        combo = self.field(key, W.QComboBox)
        index = combo.findData(value)
        self.assertGreaterEqual(index, 0)
        combo.setCurrentIndex(index)
        flush()

    def wait(self):
        for _ in range(2):
            self.assertTrue(C.QThreadPool.globalInstance().waitForDone(4000))
            flush()
        self.assertFalse(self.errors, self.errors)


class Training(HistoryCase):
    def setUp(self):
        super().setUp()
        self.w.enter_demo("logan")
        flush()

    def tearDown(self):
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_find_filter_reset_and_open_exact(self):
        w = self.w
        active = w.lab.live
        w.navigate("history")
        flush()
        self.click("manage:demo-kalina")
        self.click("filterCar")
        self.assertEqual(len(w.active.findChildren(HistoryRow)), 2)
        w.active.search.setText("p0301")
        flush()
        self.assertFalse(w.active.findChildren(HistoryRow))
        self.click("clearHistoryFilter")
        self.assertEqual(len(w.active.findChildren(HistoryRow)), 5)
        w.active.search.setText("18 дек.")
        w.change_theme(THEMES[1])
        flush()
        self.assertEqual(len(w.active.findChildren(HistoryRow)), 1)
        self.click("open:past-2")
        self.assertTrue(w.archive)
        self.assertEqual(
            (w.lab.live, w.demo.session, w.demo.km), (active, "past-2", 84376)
        )

    def test_edit_twice_does_not_change_archive(self):
        w = self.w
        self.click("carEdit")
        self.field("km").setText("3.4")
        self.click("save")
        self.assertIsNotNone(w.sheet)
        self.field("km").setText("9999999")
        self.field("year").setText("1965")
        self.field("engine").setText("М" * 36)
        self.field("name").setText("А" * 46)
        self.click("save")
        car = w.lab.cards["demo-logan"]
        self.assertEqual(
            (len(car.name), len(car.engine), car.year, car.km),
            (45, 35, "1965", 9999999),
        )
        self.assertEqual(w.lab.record("past-2").km, 84376)
        w.navigate("history")
        flush()
        self.click("manage:demo-logan")
        self.click("editVehicle")
        self.field("name").setText(" Семейная ")
        self.click("save")
        self.click("open:past-2")
        self.assertEqual((w.demo.name, w.demo.km), ("Семейная", 84376))
        w.enter_demo("logan")
        self.assertEqual(w.demo.km, 9999999)

    def test_recognize_decline_new_and_private(self):
        w = self.w
        w.example("fresh")
        first = w.demo.session
        self.click("cancel")
        self.assertFalse(w.demo.linked)
        self.click("recognize")
        self.field("name").setText("  ")
        self.click("save")
        self.assertIsNotNone(w.sheet)
        self.field("name").setText(" Вторая машина ")
        self.click("save")
        w.example("fresh")
        self.assertEqual(
            (w.demo.name, w.demo.vehicle_id),
            ("Вторая машина", w.lab.record(first).vehicle_id),
        )
        w.private = True
        w.example("fresh")
        self.assertFalse(w.demo.linked)
        self.assertEqual(w.demo.binding, "private")
        w.car_info()
        self.assertIsNone(w.sheet)
        w.reset_demo()
        self.assertEqual(len(w.lab.cards), 2)

    def test_manual_create_detach_and_next_session(self):
        w = self.w
        w.example("missing")
        sid = w.demo.session
        flush()
        self.click("assign")
        self.choose("assignCar", "new")
        self.field("name").setText("Второй Logan")
        self.click("save")
        self.assertEqual(w.demo.binding, "manual")
        key = w.demo.vehicle_id
        w.example("missing")
        self.assertIsNone(w.demo.vehicle_id)
        w.open_demo_record(sid)
        w.navigate("diag")
        flush()
        self.click("memo")
        self.click("assign")
        self.choose("assignCar", "")
        self.click("save")
        self.assertIsNone(w.demo.vehicle_id)
        self.assertEqual(w.lab.links, [(sid, None, key), (sid, key, None)])

    def test_memo_cancel_limit_save_and_reset(self):
        w = self.w
        w.navigate("diag")
        flush()
        self.click("memo")
        self.field("memo", W.QPlainTextEdit).setPlainText("текст")
        self.click("cancel")
        self.assertFalse(w.demo.memo)
        self.click("memo")
        field = self.field("memo", W.QPlainTextEdit)
        field.setPlainText("А" * 801)
        self.click("save")
        self.assertIsNotNone(w.sheet)
        field.setPlainText("  " + "Б" * 800 + " ")
        self.click("save")
        self.assertEqual(w.demo.memo, "Б" * 800)
        w.navigate("history")
        w.active.search.setText("ббб")
        self.assertEqual(len(w.active.findChildren(HistoryRow)), 1)
        w.reset_demo()
        self.assertFalse(w.demo.memo)
        self.assertEqual(w.history_filter[True], ("", "all"))

    def test_compare_prior_change_group_partial_and_repair(self):
        w = self.w
        active = w.lab.live
        self.click("compare")
        choice = self.field("before", W.QComboBox)
        self.assertEqual((choice.count(), choice.currentData()), (2, "past-2"))
        self.assertIn("смена групп", " ".join(w.lab.changes(active)))
        self.choose("before", "past-0")
        self.click("openBefore")
        self.assertEqual((w.demo.session, w.lab.live), ("past-0", active))
        w.compare()
        self.assertNotIn("openBefore", w.sheet.actions)
        w.sheet.reject()
        w.example("partial")
        w.compare()
        self.assertIn("openBefore", w.sheet.actions)
        self.assertIn("сравнение недоступно", " ".join(w.lab.changes(w.demo.session)))
        w.sheet.reject()
        w.example("repair")
        self.assertIn("не повторился", " ".join(w.lab.changes(w.demo.session)))


class Owner(HistoryCase):
    def test_saved_note_and_binding_after_reopen(self):
        w = self.w
        sid = self.scan()["id"]
        self.load.reset_mock()
        w.navigate("history")
        self.wait()
        self.click(f"open:{sid}")
        self.click("assign")
        self.wait()
        self.choose("assignCar", "new")
        self.field("name").setText("Личный Logan")
        self.field("km").setText("64000")
        self.click("save")
        self.wait()
        self.assertIn("Личный Logan", w.active.result.toPlainText())
        self.click("memo")
        self.wait()
        self.field("memo", W.QPlainTextEdit).setPlainText("Стучит")
        self.click("save")
        self.wait()
        self.assertEqual(engine_log.exact_session(sid)["memo"], "Стучит")
        w.enter_demo("logan")
        w.navigate("history")
        w.active.search.setText("стучит")
        self.assertFalse(w.active.findChildren(HistoryRow))
        w.leave_demo("history")
        self.wait()
        self.assertEqual(w.active.history.search.text(), "")
        other = self.open()
        other.navigate("history")
        self.wait()
        page = other.active.history
        page.search.setText("стучит")
        self.assertEqual(len(page.findChildren(HistoryRow)), 1)
        self.assertEqual(page.records[0].km, 64000)
        self.load.assert_not_called()

    def test_same_model_and_distinct_sessions(self):
        first = self.scan()["id"]
        second = self.scan()["id"]
        self.load.reset_mock()
        car = history.bind(first, new={"name": "Logan"})
        other = history.bind(second, new={"name": "Logan"})
        w = self.w
        w.navigate("history")
        self.wait()
        page = w.active.history
        page.filter.setCurrentIndex(page.filter.findData(other))
        flush()
        self.assertEqual(
            [x.item.session_id for x in page.findChildren(HistoryRow)], [second]
        )
        self.click(f"open:{second}")
        self.click("compare")
        self.wait()
        self.assertNotIn("openBefore", w.sheet.actions)
        w.sheet.reject()
        history.bind(second, car)
        self.click("compare")
        self.wait()
        self.assertEqual(self.field("before", W.QComboBox).currentData(), first)
        self.click("openBefore")
        self.wait()
        self.assertEqual(w.active.selected["id"], first)
        self.load.assert_not_called()
