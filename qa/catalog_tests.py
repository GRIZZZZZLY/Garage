import os
from unittest.mock import patch
from qa.first_tests import WizardCase, texts
from qa.qt_tests import ROOT, W, flush
from qa.review_tests import choose
from garage import catalog as m


class CatalogScreen(WizardCase):
    def capture(self, key, d):
        if os.getenv("GARAGE_CATALOG_SHOTS"):
            flush()
            self.assertTrue(d.grab().save(str(ROOT / "qa" / ("4.0-" + key + ".png"))))

    def catalog(self):
        self.w.navigate("tune")
        self.click("catalog")
        return self.w.sheet

    def test_g38_39(self):
        d = self.catalog()
        self.assertNotIn("LAB-BODY", texts(d))
        choose(d.tabs, "models")
        self.assertIn("Описание версии S1 отсутствует", texts(d))
        choose(d.tabs, "list")
        d.install.click()
        self.assertEqual(d.lib.current().version, m.BASE)
        self.assertIn("LAB-BODY", d.preview.text())
        self.capture("preview", d)
        d.commit.click()
        d.go.click()
        flush()
        self.assertIn("появилась 1 функция", d.info.text())
        self.assertIn("Требуется проверка", texts(d))
        self.capture("notice", d)
        choose(d.model, "s2")
        self.assertNotIn("Освещение при выходе", texts(d))
        choose(d.model, "s1")
        self.assertFalse(d.info.text())
        self.assertFalse(d.read.isEnabled())
        d.consent.click()
        d.read.click()
        flush()
        self.assertIn("Выключено", texts(d))
        self.capture("snapshot", d)
        self.click("close")
        d = self.catalog()
        d.go.click()
        self.assertFalse(d.info.text())
        self.assertIn("Выключено", texts(d))
        choose(d.tabs, "list")
        d.remove.click()
        d.commit.click()
        d.go.click()
        flush()
        self.assertIn("Описание версии S1 отсутствует", texts(d))
        self.assertIn("Выключено", d.details.text())
        self.assertFalse(d.read.isVisible())
        self.load.assert_not_called()

    def test_g40_41(self):
        d = self.catalog()
        d.install.click()
        d.commit.click()
        d.go.click()
        for case, text in (
            ("off", "Выключено"),
            ("silent", "Нет ответа"),
            ("unknown", "Нет трактовки"),
        ):
            choose(d.case, case)
            d.consent.click()
            d.read.click()
            flush()
            self.assertIn(text, d.details.text())
            self.assertFalse(d.consent.isChecked())
        choose(d.case, "changed")
        d.consent.click()
        d.read.click()
        self.assertIn("изменилось", d.status.text())
        self.assertEqual(len(d.lib.history(d.unit)), 3)
        choose(d.first, 1)
        choose(d.last, 2)
        self.assertIn("Недостаточно", d.details.text())
        path = self.dir / "report.txt"
        with patch.object(
            W.QFileDialog, "getSaveFileName", return_value=(str(path), "")
        ):
            d.export.click()
        self.assertIn(m.LABEL, path.read_text(encoding="utf-8"))
        choose(d.model, "old")
        choose(d.link, "can")
        self.assertIn("линию K-Line", texts(d))
        self.capture("kalina", d)
        choose(d.model, "logan")
        self.assertIn("Двигатель", texts(d))
        d.query.setText("xxx")
        flush()
        self.assertIn("ничего не найдено", texts(d))
        choose(d.model, "logan2")
        self.assertFalse(d.read.isVisible())
        choose(d.tabs, "matrix")
        self.capture("matrix", d)
        self.load.assert_not_called()

    def test_two_units(self):
        d = self.catalog()
        d.install.click()
        d.commit.click()
        d.go.click()
        choose(d.model, "logan")
        choose(d.case, "partial")
        d.consent.click()
        d.read.click()
        flush()
        self.assertIn("Прочитано · Выключено", texts(d))
        self.assertIn("Нет ответа", texts(d))
        self.assertEqual(len(d.lib.history(d.models["cluster"])), 1)
        self.capture("partial", d)
        choose(d.system, "Двигатель")
        self.assertNotIn("Нет ответа", texts(d))
        choose(d.model, "cluster")
        self.assertIn("Нет ответа", d.details.text())
        self.load.assert_not_called()

    def test_twenty(self):
        d = self.catalog()
        d.go.click()
        d.rows = [
            m.Card(
                "Функция " + str(i),
                "Система",
                m.STATES[1],
                "Требуется проверка",
                "Учебные данные",
            )
            for i in range(1, 21)
        ]
        d.render()
        flush()
        self.assertEqual(d.cards.count(), 20)
        d.query.setText("Функция 20")
        flush()
        self.assertEqual(d.cards.count(), 1)
        self.assertIn("Функция 20", texts(d))
        self.assertFalse(d.read.isVisible())

    def test_anonymous(self):
        r = self.poll()
        sent = list(self.dev.sent)
        self.w.extra("fw", sid=r.session_id)
        self.settle()
        self.click("technical")
        self.assertIn("7E8", texts(self.w.sheet))
        self.assertNotIn("P0301", texts(self.w.sheet))
        self.assertEqual(sent, self.dev.sent)
