"""G27, G28. Только подменный драйвер из qa.offline и временный журнал."""

import os
from unittest.mock import patch

from garage import brief, history, passport
from qa.first_tests import WizardCase, texts
from qa.qt_tests import ROOT, W, flush


class Passport(WizardCase):
    def capture(self, key):
        if os.getenv("GARAGE_PASSPORT_SHOTS"):
            flush()
            self.assertTrue(
                self.w.sheet.grab().save(str(ROOT / "qa" / ("3.2-" + key + ".png")))
            )

    def display(self, key="passport"):
        self.click(key)
        self.wait(lambda: self.w.sheet is not None and key not in self.w.sheet.actions)
        self.settle()
        return self.w.sheet

    def test_G27(self):
        vin = b"XTA219210J0123456"
        self.vin(vin)
        first = self.poll(True, "Семейный автомобиль")
        self.assertEqual(passport.title({"fields": list(first.automatic)}), "LADA")
        original = brief.report(first)
        self.display()
        self.assertIn("Granta, Kalina", texts(self.w.sheet))
        self.capture("variants")
        dlg = self.display("editPassport")
        dlg.findChild(W.QLineEdit, "passport_year").setText("2017")
        dlg.findChild(W.QLineEdit, "passport_model").setText("Моя модель")
        self.display("savePassport")
        self.assertIn("Указано владельцем", texts(self.w.sheet))
        self.click("close")
        again = self.poll(True)
        self.assertEqual(again.vehicle_id, first.vehicle_id)
        self.assertEqual(dict(again.owner), {"year": "2017", "model": "Моя модель"})
        self.assertIn("2017", brief.report(again))
        self.assertEqual(brief.report(history.catalog()[1][-1]), original)
        self.assertNotIn(vin.decode(), brief.report(again, shop=True))
        self.assertNotIn(vin, self.log.read_bytes())
        self.w.navigate("home")
        self.settle()
        self.display("last")
        self.assertIn("Моя модель", texts(self.w.sheet))

    def test_G28(self):
        self.vin(b"XTA219210G0123456")
        from garage.engine import Session

        details = Session.details

        def version(sw):
            return patch.object(
                Session,
                "details",
                lambda obj: {
                    **details(obj),
                    "versions": {"7E8": sw, "7EA": "Отсутствует"},
                },
            )

        with version("A.1"):
            first = self.poll(True, "Семейный автомобиль")
        old = brief.report(history.catalog()[1][0])
        with version("B.2"):
            self.poll(True)
        cards, (new, prior) = history.catalog()
        self.assertEqual(prior.session_id, first.session_id)
        self.assertEqual(len(cards), 1)
        self.assertEqual(new.vehicle_id, prior.vehicle_id)
        self.assertEqual(new.versions, (("7E8", "B.2"),))
        self.assertIn("версия ПО", new.warning)
        self.assertFalse(history.compatible(prior, new, "7E8"))
        self.assertEqual(old, brief.report(prior))
        self.assertNotIn("A.1", brief.report(new))
        self.w.open_session(new.session_id)
        self.settle()
        self.assertIn("Повторно проверьте блок", texts(self.w.active))
        self.display()
        self.assertIn("B.2", texts(self.w.sheet))
        self.assertNotIn("A.1", texts(self.w.sheet))
        self.capture("change")

    def test_confirm(self):
        self.vin(b"XTA219210G0123456")
        self.poll(True, "Семейный автомобиль")
        self.display()
        self.capture("passport")
        dlg = self.display("editPassport")
        dlg.findChild(W.QAbstractButton, "confirmPassport").click()
        self.assertEqual(dlg.findChild(W.QLineEdit, "passport_model").text(), "Kalina")
        self.assertEqual(dlg.findChild(W.QLineEdit, "passport_engine").text(), "")
        self.capture("edit")
        dlg.findChild(W.QLineEdit, "passport_engine").setText("11186")
        self.display("savePassport")
        self.assertIn("Определено по справочнику · Kalina", texts(self.w.sheet))
        self.assertIn("11186", texts(self.w.sheet))
        self.assertFalse(self.dev.is_open)

    def test_unknown(self):
        self.vin(None)
        self.poll(True)
        self.display()
        self.assertIn("Неизвестно", texts(self.w.sheet))
        self.assertNotIn("editPassport", self.w.sheet.actions)

    def test_preview(self):
        self.w.navigate("history")
        self.settle()
        dlg = self.display("previewVIN")
        entry = dlg.findChild(W.QLineEdit, "vinInput")
        entry.setText("123")
        self.click("decodeVIN")
        self.assertIn("Проверьте длину", texts(dlg))
        entry.setText("1hgcm82633a004352")
        self.display("decodeVIN")
        self.assertIn("J30A4", texts(self.w.sheet))
        self.assertIn("Accord", texts(self.w.sheet))
        self.capture("preview")
        self.click("close")
        self.assertFalse(self.log.exists())
        self.assertFalse((self.dir / "garage-vin.key").exists())
        self.load.assert_not_called()
