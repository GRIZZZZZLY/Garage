"""Проверка фактического текста страниц PDF с помощью QtPdf."""

from dataclasses import replace
from PySide6.QtPdf import QPdfDocument
from qa.first_tests import WizardCase
from garage import brief, review_demo
from garage.service import Job
from garage_qt.reports import to_pdf


class ReviewPdf(WizardCase):
    def test_both(self):
        job = Job("МеткаРаботы", "2024-12-01", 5, "ТО", 876543)
        r = replace(
            review_demo.sample("trip"), memo="МеткаЗаметки " + "A" * 17 + " " + "b" * 64
        )
        for shop in (True, False):
            for index, (notes, care, cost) in enumerate(
                (
                    (False, False, False),
                    (True, False, False),
                    (False, True, False),
                    (False, False, True),
                    (True, True, True),
                )
            ):
                path = self.dir / f"{shop}-{index}.pdf"
                to_pdf(
                    path,
                    brief.report(
                        r,
                        shop,
                        notes,
                        [job] if care else [],
                        expenses=cost,
                        costs=[job] if cost and not care else (),
                    ),
                )
                doc = QPdfDocument(self.w)
                doc.load(str(path))
                self.assertEqual(doc.status(), QPdfDocument.Status.Ready)
                text = " ".join(
                    " ".join(
                        doc.getAllText(n).text() for n in range(doc.pageCount())
                    ).split()
                )
                doc.close()
                for word, expected in (
                    ("Учебные данные", True),
                    ("Проверка неполная", True),
                    ("МеткаЗаметки", notes),
                    ("МеткаРаботы", care),
                    ("8 765,43", cost),
                    ("A" * 17, False),
                    ("b" * 18, False),
                ):
                    self.assertEqual(word in text, expected, (word, text))
