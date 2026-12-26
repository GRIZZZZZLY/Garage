"""Окна 3.1 и результаты подменного драйвера. Только через qa.offline."""

import os
from unittest.mock import patch

# В режиме чтения PDF используем полный Qt разработчика до подгрузки Essentials.
if os.getenv("GARAGE_READ_PDF"):
    from PySide6.QtPdf import QPdfDocument

from qa.first_tests import A, B, WizardCase, texts
from qa.qt_tests import ROOT, C, W, QTest, flush
from garage import brief, codes, history
from garage_qt.reports import to_pdf


class CodebookTests(WizardCase):
    def capture(self, name):
        if os.getenv("GARAGE_CODE_SHOTS"):
            flush()
            widget = self.w.sheet or self.w
            self.assertTrue(widget.grab().save(str(ROOT / "qa" / f"3.1-{name}.png")))

    def open_book(self):
        self.click("codebook")
        self.settle()
        dlg = self.w.sheet
        self.assertIsNotNone(dlg.book)
        return dlg

    def query(self, dlg, value):
        dlg.query.setText(value)
        self.wait(lambda: not dlg.timer.isActive())
        return texts(dlg)

    def test_D01_clean_keyboard(self):
        self.w.navigate("diag")
        self.settle()
        dlg = self.open_book()
        self.assertIn("9 533", texts(dlg))
        self.assertIn("P0301", self.query(dlg, "ПрОпУсКи"))
        self.assertLessEqual(len(dlg.entries), dlg.PAGE)
        self.query(dlg, "пропуски")
        self.capture("search")
        found = dlg.findChild(W.QAbstractButton, "found:P0301")
        found.setFocus()
        QTest.keyClick(found, C.Qt.Key_Return)
        flush()
        self.assertIn("GM 19-NA-219", texts(dlg))
        QTest.keyClick(dlg.findChild(W.QAbstractButton, "codeBack"), C.Qt.Key_Return)
        flush()
        self.assertIn("P0301", texts(dlg))
        dlg.query.setFocus()
        result = self.query(dlg, "p0301")
        self.assertIn(codes.MEANINGS["P0301"], result)
        self.assertNotIn("Обнаружено", result)
        self.assertNotIn("Стоп-кадр", result)
        self.assertIn("Нет проверенной", self.query(dlg, "P1337"))
        self.assertIn("Нет связи с ECM", self.query(dlg, "u0100"))
        QTest.keyClick(dlg.query, C.Qt.Key_Escape)
        flush()
        self.assertIsNone(self.w.sheet)
        self.assertIsNone(self.w.selection.sid)
        self.assertFalse(self.log.exists())
        self.load.assert_not_called()
        self.assertEqual(self.dev.sent, [])

    def test_D03_card_history_assistant_and_pdf(self):
        self.dev.responses["03"] = b"7E8 04 43 01 07 00\r7E9 02 43 00"
        self.dev.responses["020200"] = b"7E8 05 42 02 00 07 00\r7E9 05 42 02 00 00 00"
        item = self.poll()
        title = "Система управления КПП — неисправность"
        self.assertIn(title, texts(self.w.active))
        self.w.resize(1280, 1000)
        flush()
        self.click("issue:P0700")
        self.settle()
        self.capture("session")
        self.assertIn("Стоп-кадр № 0", self.w.sheet.body.text())
        for word in (
            title,
            "Обнаружено в этой проверке",
            "OBDScanner",
            "7E8",
            "совпадает",
        ):
            self.assertIn(word, texts(self.w.sheet))
        self.click("ask:P0700")
        self.settle()
        answer = self.w.active.findChild(W.QPlainTextEdit, "dialogue").toPlainText()
        self.assertIn(title, answer)
        self.assertIn("OBDScanner", answer)
        self.w.navigate("history")
        self.settle()
        self.w.active.history.search.setText("управления КПП")
        flush()
        row = self.w.active.findChild(W.QAbstractButton, "open:" + str(item.session_id))
        self.assertTrue(row.isVisible())
        self.assertIn(title, row.toolTip())
        for shop in (True, False):
            html = brief.report(item, shop)
            self.assertIn(title, html)
            self.assertIn("OBDScanner", html)
            path = self.dir / f"report-{shop}.pdf"
            to_pdf(path, html)
            self.assertTrue(path.read_bytes().startswith(b"%PDF-"))
            if os.getenv("GARAGE_READ_PDF"):
                doc = QPdfDocument(self.w)
                doc.load(str(path))
                self.assertEqual(doc.status(), QPdfDocument.Status.Ready)
                content = " ".join(
                    doc.getAllText(n).text() for n in range(doc.pageCount())
                )
                doc.close()
                for key in ("P0700", title, "OBDScanner", "af1ca44704", "7E8"):
                    self.assertIn(key, " ".join(content.split()))

    def test_G26_D04_D07_separate_facts(self):
        self.partial()
        item = self.poll()
        self.assertEqual(item.codes, ("P0420",))
        self.assertEqual(item.status, "partial")
        self.assertIsNone(item.vehicle_id)
        self.assertEqual(item.result.at("7E9").get("07").status, "missing")
        self.assertIn("Автомобиль не определён", texts(self.w.active))
        self.w.resize(1366, 1080)
        flush()
        self.capture("partial")
        before = self.log.read_bytes()
        wire = self.dev.sent.copy()
        dlg = self.open_book()
        found = self.query(dlg, "P0420")
        self.assertIn("7E8 · Сохранён", found)
        self.assertIn("Стоп-кадр № 0", found)
        self.assertNotIn("7E9", found)
        missing = self.query(dlg, "p0301")
        self.assertIn("не получен в прочитанных группах", missing)
        self.assertNotIn("Обнаружено", missing)
        self.assertNotIn("Блок зарегистрировал", missing)
        self.assertNotIn("Стоп-кадр", missing)
        self.capture("missing")
        dlg.reject()
        flush()
        self.w.navigate("assistant")
        self.settle()
        field = self.w.active.findChild(W.QLineEdit, "chat")
        field.setText("Что означает P0301?")
        QTest.keyClick(field, C.Qt.Key_Return)
        flush()
        reply = self.w.active.findChild(W.QPlainTextEdit, "dialogue").toPlainText()
        for word in (
            "Чтение неполное",
            "не получен в прочитанных группах",
            "Справка",
            "P0420",
            codes.MEANINGS["P0301"],
        ):
            self.assertIn(word, reply)
        self.assertNotIn("Кодов нет", reply)
        self.assertEqual(self.log.read_bytes(), before)
        self.assertEqual(history.catalog()[1][0].codes, ("P0420",))
        for shop in (True, False):
            self.assertNotIn("P0301", brief.report(item, shop))
        self.assertEqual(wire, self.dev.sent)

    def test_D08_unavailable(self):
        self.settle()
        with patch.object(codes, "REFERENCE", self.dir / "отсутствует.sqlite3"):
            self.w.navigate("diag")
            dlg = self.open_book()
            self.assertIn("Справочник недоступен", self.query(dlg, "p0700"))
            self.assertIn(codes.MEANINGS["P0420"], self.query(dlg, "p0420"))
            dlg.reject()
            self.dev.responses["03"] = b"7E8 04 43 01 07 00\r7E9 02 43 00"
            item = self.poll()
            for word in ("P0700", "Справочник недоступен", codes.MEANINGS["P0133"]):
                self.assertIn(word, texts(self.w.active))
            self.assertIn("Справочник недоступен", brief.report(item))
            to_pdf(self.dir / "без базы.pdf", brief.report(item, True))
        restored = history.catalog()[1][0]
        self.assertIn("OBDScanner", restored.result.issues[0].reference)
        self.assertIn(codes.UNKNOWN, restored.result.issues[0].provenance)

    def test_D09_aba(self):
        items = []
        for i, vin in enumerate((A, B, A)):
            self.vin(vin)
            self.dev.responses["03"] = (
                b"7E8 04 43 01 07 00\r7E9 02 43 00"
                if i != 1
                else b"7E8 04 43 01 13 37\r7E9 02 43 00"
            )
            item = self.poll(True, "Автомобиль" if i < 2 else None)
            items.append(item)
            dlg = self.open_book()
            self.assertEqual("Обнаружено" in self.query(dlg, "p0700"), i != 1)
            dlg.reject()
            flush()
        self.assertEqual(items[0].vehicle_id, items[2].vehicle_id)
        self.assertNotEqual(items[0].vehicle_id, items[1].vehicle_id)
        self.assertEqual(
            [x.codes for x in history.catalog()[1]], [x.codes for x in items[::-1]]
        )
        self.assertNotIn("P0700", brief.report(items[1]))

    def test_D10_narrow_and_pages(self):
        self.w.navigate("diag")
        self.settle()
        for size in ((1366, 768), (1280, 800), (911, 512), (390, 844)):
            self.w.resize(*size)
            flush()
            dlg = self.open_book()
            self.query(dlg, "датчик")
            first = dlg.entries[0]
            QTest.keyClick(
                dlg.findChild(W.QAbstractButton, "nextCodes"), C.Qt.Key_Return
            )
            flush()
            self.assertNotEqual(first, dlg.entries[0])
            self.assertLessEqual(dlg.area.widget().width(), dlg.area.viewport().width())
            longest = max(dlg.book.entries.values(), key=lambda x: len(x.title))
            self.assertIn(longest.title, self.query(dlg, longest.code))
            self.assertLessEqual(dlg.area.widget().width(), dlg.area.viewport().width())
            self.assertLessEqual(dlg.width(), self.w.width())
            self.assertLessEqual(dlg.height(), self.w.height())
            dlg.query.setFocus()
            QTest.keyClick(dlg.query, C.Qt.Key_Tab)
            flush()
            self.assertIsNot(dlg.focusWidget(), dlg.query)
            dlg.reject()
            flush()
