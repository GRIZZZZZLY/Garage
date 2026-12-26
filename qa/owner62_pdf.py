"""Проверка настоящих страниц QtPdf. Сохранение эталонов только по запросу."""

import os
from dataclasses import replace
from PySide6.QtPdf import QPdfDocument
from qa.first_tests import WizardCase, ROOT, C
from garage import brief, review_demo
from garage_qt.demo_data import fixture
from garage_qt.reports import to_pdf, short_document


class Pdf62(WizardCase):
    def render(self, kind, name, service=False):
        result = fixture(kind)
        check = replace(
            review_demo.sample("complete"),
            result=result,
            status=result.status,
            km=0,
            memo="МеткаЗаметки",
            name="Renault Logan II" if service else "Фамилия COM12",
        )
        html = brief.report(check, shop=True) if service else short_document(check)
        save = os.getenv("GARAGE62_SHOTS")
        path = (
            ROOT / "qa" if save and name != "many" else self.dir
        ) / f"6.2-{name}.pdf"
        to_pdf(path, html)
        doc = QPdfDocument(self.w)
        doc.load(str(path))
        self.assertEqual(doc.status(), QPdfDocument.Status.Ready)
        text = " ".join(
            " ".join(doc.getAllText(n).text() for n in range(doc.pageCount())).split()
        )
        if save:
            (ROOT / "tmp" / "garage-ui" / "62").mkdir(parents=True, exist_ok=True)
            for n in range(doc.pageCount()):
                doc.render(n, C.QSize(525, 743)).save(
                    str(ROOT / "tmp" / "garage-ui" / "62" / f"{name}-{n}.png")
                )
        self.assertIn("Garage Lab", text)
        self.assertIn("Garage Lab", doc.metaData(QPdfDocument.MetaDataField.Title))
        self.assertIn("Garage Lab", doc.metaData(QPdfDocument.MetaDataField.Creator))
        pages = doc.pageCount()
        width = doc.pagePointSize(0).width()
        doc.close()
        self.assertAlmostEqual(width, 595, delta=2)
        if not service:
            self.assertEqual(pages, 1, (pages, text))
            self.assertIn("ДЕМО · УЧЕБНЫЕ ДАННЫЕ", text)
            self.assertIn("0 км", text)
            self.assertIn("подвеску", text)
            for x in ("Фамилия", "COM12", "МеткаЗаметки"):
                self.assertNotIn(x, text)
        return text

    def test_G62_27_page(self):
        self.assertIn(
            "В прочитанных группах кодов нет", self.render("clean", "owner-ok")
        )

    def test_G62_28_many(self):
        t = self.render("many", "many")
        for x in ("32", "P0301", "Ещё записей · 28", "для сервиса"):
            self.assertIn(x, t)

    def test_G62_29_partial(self):
        t = self.render("gap", "owner-partial")
        for x in ("Получена часть данных", "P0301", "5 из 6", "7E9"):
            self.assertIn(x, t)

    def test_dense_page(self):
        from garage.results import Field
        from garage.readiness import decode

        model = fixture("many")
        b = model.blocks[0]
        fields = {
            **b.fields,
            "0101": Field("ok", decode(0x8007FFFF)),
            "07": Field("missing"),
            "0A": Field("missing"),
        }
        blocks = tuple(
            replace(b, fields=fields, address=f"18DAF1{i:02X}") for i in range(8)
        )
        check = replace(
            review_demo.sample("complete"),
            result=replace(model, blocks=blocks, status="partial"),
            status="partial",
        )
        path = self.dir / "dense.pdf"
        to_pdf(path, short_document(check))
        doc = QPdfDocument(self.w)
        doc.load(str(path))
        pages = doc.pageCount()
        content = " ".join(doc.getAllText(0).text().split())
        doc.close()
        self.assertEqual(pages, 1, content)
        self.assertIn("Ещё записей · 252", content)
        self.assertIn("подвеску", content)

    def test_G62_30_demo(self):
        self.assertIn("P0301", self.render("saved", "owner-errors"))
        self.assertIn("P0301", self.render("saved", "service", True))
