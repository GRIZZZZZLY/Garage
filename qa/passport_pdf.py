"""Дополнительная проверка текста PDF с полным Qt, без транспорта."""

from PySide6.QtPdf import QPdfDocument
from qa.passport_tests import WizardCase
from garage import brief, history
from garage_qt.reports import to_pdf


class PassportPDF(WizardCase):
    def test_pdf(self):
        vin = b"XTA219210G0123456"
        self.vin(vin)
        first = self.poll(True, "Проверка")
        history.save_card(
            first.vehicle_id, name="Проверка", model="Вариант", year="2015"
        )
        item = self.poll(True)
        for shop in (False, True):
            path = self.dir / f"passport-{shop}.pdf"
            to_pdf(path, brief.report(item, shop))
            doc = QPdfDocument(self.w)
            doc.load(str(path))
            self.assertEqual(doc.status(), QPdfDocument.Status.Ready)
            content = " ".join(doc.getAllText(n).text() for n in range(doc.pageCount()))
            for word in (
                "Паспорт",
                "Kalina",
                "Вариант",
                "2015",
                "2016",
                "владельцем",
                "справочнику",
            ):
                self.assertIn(word, content)
            self.assertNotIn(vin.decode(), content)
            doc.close()
