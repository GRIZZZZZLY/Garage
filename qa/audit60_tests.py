"""Garage 6.0. Регрессия по аудиту 5.5 на временной базе, без реального адаптера."""

from itertools import count
from unittest.mock import patch

from qa.offline import install
from qa.first_tests import WizardCase, texts
from qa.qt_tests import C, G, QTest, flush
from garage import history, review, review_store
from garage.service import Book, Job
from garage_qt.review import ReviewDialog
from garage_qt.dashboard import Panel, reading


def setUpModule():
    install()


class Garage60(WizardCase):
    def setUp(self):
        super().setUp()
        self.w.set_mode(False)
        self.clip = self.enterContext(patch("garage_qt.log_preview.clipboard"))
        self.settle()

    def test_owner_return(self):
        w = self.w
        self.click("tryDemo")
        sid = w.demo.session
        w.navigate("home")
        self.settle()
        overview = texts(w.active)
        self.click("openResult")
        self.assertNotEqual(overview, texts(w.active))
        self.click("technical")
        self.assertFalse(w.expert)
        self.assertTrue(w.details_only)
        self.assertEqual(w.settings.value("viewMode"), "owner")
        w.active.change("values")
        self.assertTrue(w.details_only)
        self.click("backSimple")
        self.assertEqual(w.active.session_id, sid)
        self.assertFalse(w.details_only)
        for key in ("ownerPdf", "shopPdf"):
            self.click(key)
            self.settle()
            self.assertTrue(w.shell.tabs["diag"].isChecked())
            self.click("backToCheck")
            self.assertEqual(w.active.session_id, sid)
        self.click("technical")
        w.navigate("history")
        w.navigate("diag")
        self.assertFalse(w.details_only)
        self.assertFalse(self.dev.sent)

    def test_journal_return(self):
        self.partial()
        item = self.poll()
        self.click("technical")
        self.settle()
        self.assertIn("P0420", texts(self.w.active))
        self.click("backSimple")
        self.click("shopPdf")
        self.settle()
        self.click("backToCheck")
        self.assertEqual(self.w.active.session_id, item.session_id)
        self.assertFalse(self.w.expert)

    def test_filter_operation(self):
        w = self.w
        self.dev.responses["0120"] = b"7E8 06 41 20 00 00 00 00"
        self.poll(kind="maps")
        with patch("garage.series.monotonic", side_effect=count(0, 12)):
            self.poll(kind="capture")
        self.partial()
        item = self.poll()
        w.navigate("history")
        self.settle()
        page = w.active.history
        self.assertEqual(len(page.records), 3)
        idx = page.state.findData("partial")
        page.state.setCurrentIndex(idx)
        self.assertEqual([r.session_id for r in page.results], [item.session_id])
        for kind in ("monitor", "supported"):
            page.state.setCurrentIndex(page.state.findData(kind))
            self.assertEqual([r.kind for r in page.results], [kind])
        for state in ("interrupted", "cancelled", "error"):
            self.assertGreater(page.state.findData(state), 0)
            page.state.setCurrentIndex(page.state.findData(state))
            self.assertFalse(page.results)

    def test_pair_index(self):
        w = self.w
        self.click("tryDemo")
        w.navigate("history")
        self.settle()
        page = w.active
        for query in ("P0301", "Kalina", "нет такого имени", ""):
            with patch.object(history, "comparable", side_effect=AssertionError):
                page.search.setText(query)
                flush()
            self.assertEqual(
                page.available_pairs,
                list(history.comparable(page.records, page.results)),
            )

    def test_no_ports(self):
        self.driver.ports.return_value = []
        self.w.open_usb()
        d = self.w.adapter
        self.assertFalse(d.read_step.isVisible())
        d.scan_button.click()
        self.wait(lambda: not d.busy)
        self.assertEqual(d.scan_button.text(), "Повторить поиск")
        self.assertFalse(d.manual.isChecked() or d.read_step.isVisible())
        self.assertFalse(self.dev.opened)
        d.reject()

    def test_archive(self):
        p = Panel(self.w, live=False)
        self.addCleanup(p.deleteLater)
        p.update_points(
            [
                dict(t=1, pid=12, values={"7E8": 1000}),
                dict(t=9, pid=5, values={"7E8": 60}),
            ],
            [],
        )
        self.assertIn("1000", p.gauges[0].value.text())
        self.assertNotIn("свежего", p.gauges[0].value.text())
        self.assertFalse(p.gauges[0].plot.focusPolicy() & C.Qt.TabFocus)
        self.assertTrue(p.gauges[0].plot.accessibleName())
        self.assertIn("0 км/ч", reading(13, [(1, 0), (2, None)], 9, False))
        self.assertIn("пропуск", reading(13, [(1, 0), (2, None)], 9, False))
        self.assertIn("свежего", reading(13, [(1, 0)], 9, True))

    def test_arrows(self):
        self.click("tryDemo")
        w = self.w
        w.navigate("monitor")
        self.settle()
        chart = w.active.chart
        at = chart.selected
        chart.setFocus(C.Qt.TabFocusReason)
        for key, second in (
            (C.Qt.Key_Right, at + 1),
            (C.Qt.Key_Left, at),
            (C.Qt.Key_Home, 0),
            (C.Qt.Key_Right, 1),
        ):
            QTest.keyClick(chart, key)
            self.assertEqual(chart.selected, second)
            self.assertTrue(chart.accessibleDescription())
        self.assertFalse(self.dev.sent)

    def test_clipboard_hint(self):
        self.click("tryDemo")
        w = self.w
        for width, height in ((960, 540), (911, 512), (390, 820)):
            w.resize(width, height)
            QTest.qWait(145)
            self.settle()
            self.click("aiLog")
            self.settle()
            d = w.sheet
            self.wait(lambda: d.payload is not None)
            for x in (d.alert, d.preview, d.copy_all, d.txt):
                self.assertTrue(x.isVisible())
                self.assertTrue(
                    d.rect().contains(C.QRect(x.mapTo(d, C.QPoint()), x.size()))
                )
                self.assertFalse(d.area.isAncestorOf(x))
            d.preview.setFocus(C.Qt.TabFocusReason)
            QTest.keyClick(d.preview, C.Qt.Key_End)
            flush()
            bar = d.preview.verticalScrollBar()
            self.assertEqual(bar.value(), bar.maximum())
            self.clip.assert_not_called()
            d.reject()
            self.settle()

    def case(self):
        a, b = self.poll(), self.poll()
        car = history.save_card(name="Пример")
        for r in (a, b):
            history.bind(r.session_id, car)
        rows = history.catalog()[1]
        b, a = rows
        book = Book()
        job = Job("Осмотр на модели", b.started[:10], 120, "ТО", 0)
        book.save(car, job)
        ctx = review.Context(
            "repair",
            "cold",
            "idle",
            "idle",
            "После запуска",
            a.session_id,
            "cold",
            "idle",
            next(iter(book.entries(car))),
            event_stamp=review.event_stamp(job),
        )
        review_store.save(b, ctx)
        parent = ReviewDialog(self.w, b, rows, book, ctx)

        def reopen():
            parent.personal()
            self.settle()
            child = self.w.sheet
            child.tab.setCurrentIndex(1)
            child.search.setText("P0301")
            return child

        return reopen

    def type_text(self, field, value):
        field.setFocus()
        event = G.QInputMethodEvent()
        event.setCommitString(value)
        C.QCoreApplication.sendEvent(field, event)
        flush()

    def test_draft_save(self):
        reopen = self.case()
        d = reopen()
        self.type_text(d.finding, "Осмотр")
        QTest.keyClick(d.finding, C.Qt.Key_Escape)
        self.assertTrue(d.notice.isVisible())
        d.save_close.click()
        self.assertIs(d, self.w.sheet)
        self.assertIn("Заполните", d.feedback.text())
        self.type_text(d.outcome, "Проверка")
        d.x_button.click()
        d.resume.click()
        self.assertEqual(d.finding.text(), "Осмотр")
        d.reject()
        d.save_close.click()
        self.settle()
        other = reopen()
        self.assertEqual(
            (other.finding.text(), other.outcome.text()), ("Осмотр", "Проверка")
        )
        other.reject()

    def test_draft_discard(self):
        reopen = self.case()
        d = reopen()
        self.type_text(d.finding, "Черновик")
        self.w.close()
        self.assertTrue(d.confirming and self.w.isVisible())
        QTest.keyClick(d.resume, C.Qt.Key_Escape)
        self.assertEqual(d.finding.text(), "Черновик")
        d.reject()
        d.discard.click()
        self.settle()
        other = reopen()
        self.assertFalse(other.finding.text())
        other.reject()
