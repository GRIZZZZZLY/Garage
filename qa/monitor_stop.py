"""Остановка из окна, повторное открытие того же сеанса через историю."""

import json
from qa.first_tests import WizardCase, texts
from qa.qt_tests import W


class Stop(WizardCase):
    def test_stop_with_mark(self):
        self.dev.responses["0100"] = b"7E8 06 41 00 08 10 00 00"
        d = self.probe()
        d.capture.click()
        self.wait(
            lambda: "010C" in self.dev.sent and "Запись ·" in d.result.toPlainText()
        )
        d.bookmark.click()
        d.stop_button.click()
        sent = list(self.dev.sent)
        self.wait(lambda: not d.busy)
        self.settle()
        self.assertEqual(self.dev.sent, sent)
        self.assertFalse(self.dev.is_open)
        row = self.sessions()[-1]
        self.assertEqual(row["status"], "cancelled")
        data = json.loads(row["details"])
        self.assertEqual(len(data["marks"]), 1)
        self.assertTrue(data["trace"])
        self.assertIn("Остановлено вручную", texts(self.w.active))
        self.w.navigate("history")
        self.settle()
        self.click("open:" + str(row["id"]))
        self.settle()
        self.w.active.trace.click()
        self.settle()
        self.assertEqual(self.w.sheet.findChild(W.QComboBox, "ranges").count(), 4)
        self.assertEqual(self.dev.sent, sent)
