"""Чтение отчётов с самотестами через QtPdf из окружения разработчика."""

from PySide6.QtPdf import QPdfDocument

from qa.first_tests import WizardCase
from garage import brief, history
from garage_qt.reports import to_pdf


class Reports(WizardCase):
    def test_self_tests_pdf(self):
        self.dev.responses["0100"] = (
            b"7E8 06 41 00 88 18 00 01\r7E9 06 41 00 80 08 00 00"
        )
        self.dev.responses["0101"] = (
            b"7E8 06 41 01 82 17 05 04\r7E9 06 41 01 00 0B 5E 4A"
        )
        dlg = self.probe()
        dlg.tests.setChecked(True)
        dlg.basic.click()
        self.wait(lambda: not dlg.busy)
        self.settle()
        item = history.catalog()[1][0]
        for shop in (False, True):
            path = self.dir / f"readiness-{shop}.pdf"
            to_pdf(path, brief.report(item, shop))
            doc = QPdfDocument(self.w)
            doc.load(str(path))
            self.assertEqual(doc.status(), QPdfDocument.Status.Ready)
            parts = [doc.getAllText(n).text() for n in range(doc.pageCount())]
            doc.close()
            self.assertTrue(all(x.strip() for x in parts))
            text = " ".join(" ".join(parts).split())
            for phrase in (
                "Завершено 3 из 5",
                "Завершено 2 из 5",
                "Давление наддува",
                "Лампа неисправности",
                "Не завершён",
            ):
                self.assertIn(phrase, text)
            self.assertNotIn("5 из 6", text)
