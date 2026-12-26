"""Дополнительные проверки сохранения и возврата из окна."""

from unittest.mock import patch
from itertools import count
from garage import history, review_store
from qa.first_tests import WizardCase
from qa.qt_tests import flush
from qa.review_tests import choose


class ReviewHistory(WizardCase):
    def test_monitor(self):
        self.dev.responses["0100"] = b"7E8 06 41 00 88 10 00 00"
        self.dev.responses["0101"] = b"7E8 06 41 01 00 07 05 04"
        d = self.probe()
        d.tests.setChecked(True)
        d.duration.setValue(6)
        with (
            patch("garage.series.monotonic", side_effect=count(0, 0.5)),
            patch("garage.series.sleep"),
        ):
            d.capture.click()
            self.wait(lambda: not d.busy)
        self.settle()
        sent = list(self.dev.sent)
        item = history.catalog()[1][0]
        self.click("analyse")
        self.settle()
        d = self.w.sheet
        choose(d.goal, "winter")
        self.assertIn("не запрашивались", d.top.text())
        self.assertIn("Завершено 4 из 5", d.preview.text())
        self.assertIn("Гц", d.preview.text())
        d.save.click()
        self.assertEqual(review_store.load(item).goal, "winter")
        self.click("close")
        self.w.navigate("history")
        self.settle()
        self.click("open:" + str(item.session_id))
        self.settle()
        self.w.active.analyse.click()
        self.settle()
        self.assertIn("Гц", self.w.sheet.preview.text())
        self.assertEqual(sent, self.dev.sent)

    def test_origin(self):
        r = self.poll()
        key = history.save_card(name="Проверка 1")
        key2 = history.save_card(name="Проверка 2")
        history.bind(r.session_id, key)
        self.click("analyse")
        self.settle()
        d = self.w.sheet
        choose(d.goal, "symptom")
        choose(d.symptom, "lamp")
        choose(d.detail, "Горела раньше")
        d.save.click()
        self.click("close")
        self.w.example("partial")
        self.w.navigate("diag")
        self.click("analyse")
        self.settle()
        self.assertNotIn("Горела раньше", self.w.sheet.preview.text())
        self.click("close")
        self.w.leave_demo()
        flush()
        history.bind(r.session_id, key2)
        self.w.open_session(r.session_id)
        self.settle()
        self.click("analyse")
        self.settle()
        self.assertNotIn("Горела раньше", self.w.sheet.preview.text())
        self.assertEqual(len(self.sessions()), 1)
