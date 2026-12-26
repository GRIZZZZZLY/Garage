"""Проверка двух полных маршрутов, включая подменный USB в изолированном журнале."""

import os
from garage import history, review, review_store
from qa.first_tests import WizardCase
from qa.qt_tests import ROOT, flush


def choose(ctrl, key):
    assert ctrl.findData(key) >= 0, key
    ctrl.setCurrentIndex(ctrl.findData(key))
    flush()


class Reviews(WizardCase):
    def screenshot(self, name, d):
        if os.getenv("GARAGE_REVIEW_SHOTS"):
            flush()
            self.assertTrue(d.grab().save(str(ROOT / "qa" / ("3.4-" + name + ".png"))))
            if name in ("trip", "warm"):
                (ROOT / "qa" / ("3.4-" + name + ".txt")).write_text(
                    d.out.text() + "\n\n" + d.out.text(True) + "\n", encoding="utf-8"
                )

    def open_review(self):
        self.click("analyse")
        self.settle()
        return self.w.sheet

    def demo(self):
        self.w.example("partial")
        self.w.navigate("diag")
        return self.open_review()

    def test_examples(self):
        d = self.demo()
        for key, text in (
            ("trip", "Проверка неполная. Блок 7E9 не ответил по ожидающим кодам"),
            ("complete", "В полученных группах кодов нет"),
            ("warm", review.G32),
            ("cold", "При повторном чтении P0301 не получен"),
            ("lost", "Тайм-аут"),
            ("sensors", "Ближайшее измерение"),
        ):
            choose(d.scene, key)
            self.assertIn(text, d.preview.text())
            self.assertIn(text, d.html)
            if key == "warm":
                self.assertIn("P0301", d.left.text())
                self.assertIn("Кодов нет", d.right.text())
            self.screenshot(key, d)
        choose(d.mark, 5.1)
        self.assertIn("В момент отметки данных нет", d.preview.text())
        d.graph.setFocus()
        d.graph.click()
        flush()
        self.assertIsNot(self.w.sheet, d)
        self.click("close")
        self.assertIs(self.w.sheet, d)
        self.assertIs(d.focusWidget(), d.graph)
        self.load.assert_not_called()
        self.assertEqual(history.catalog(), ({}, []))

    def test_narrow(self):
        self.w.resize(680, 510)
        flush()
        d = self.demo()
        choose(d.scene, "trip")
        self.assertFalse(d.top.visibleRegion().isEmpty())
        d.goal.setFocus()
        choose(d.goal, "symptom")
        self.assertIs(d.focusWidget(), d.goal)
        for sym in review.SYMPTOMS:
            choose(d.symptom, sym)
            self.assertIn(review.SYMPTOMS[sym][0], d.out.owner)
        self.screenshot("narrow", d)

    def good(self):
        self.dev.responses.update(
            {
                "03": b"7E8 02 43 00\r7E9 02 43 00",
                "07": b"7E8 02 47 00\r7E9 02 47 00",
                "0A": b"7E8 02 4A 00\r7E9 02 4A 00",
                "020200": b"7E8 05 42 02 00 00 00\r7E9 05 42 02 00 00 00",
            }
        )

    def test_g31(self):
        for missing in (True, False):
            self.good()
            self.dev.responses["0100"] = (
                b"7E8 06 41 00 88 18 00 01\r7E9 06 41 00 80 08 00 00"
            )
            self.dev.responses["0101"] = (
                b"7E8 06 41 01 00 07 05 04\r7E9 06 41 01 00 00 00 00"
            )
            if missing:
                self.dev.responses["07"] = b"7E8 02 47 00"
            d = self.probe()
            d.tests.setChecked(True)
            d.basic.click()
            self.wait(lambda: not d.busy)
            self.settle()
            sent = self.dev.sent.copy()
            dlg = self.open_review()
            choose(dlg.goal, "trip")
            self.assertEqual(
                dlg.out.heading,
                "Проверка неполная. Блок 7E9 не ответил по ожидающим кодам"
                if missing
                else "В полученных группах кодов нет",
            )
            for mode in (0, 1):
                choose(dlg.shop, mode)
                self.assertIn("ещё не завершена", dlg.preview.text())
                self.assertIn("В полученных группах кодов нет", dlg.preview.text())
            self.click("close")
            self.assertEqual(sent, self.dev.sent)

    def test_g32(self):
        a = self.poll()
        key = history.save_card(name="Пример")
        history.bind(a.session_id, key)
        self.good()
        b = self.poll()
        history.bind(b.session_id, key)
        from garage.service import Book, Job

        book = Book()
        book.save(key, Job("МеткаРаботы", "2024-12-01", 5, "ТО", 876543))
        work = next(iter(book.entries(key)))
        sent = self.dev.sent.copy()
        d = self.open_review()
        choose(d.goal, "repair")
        choose(d.symptom, "idle")
        choose(d.prior, a.session_id)
        choose(d.first_phase, "cold")
        choose(d.first_mode, "idle")
        choose(d.mode, "idle")
        choose(d.phase, "warm")
        self.assertIn(review.G32, d.preview.text())
        choose(d.phase, "cold")
        self.assertIn("При повторном чтении P0301 не получен", d.preview.text())
        self.assertEqual(review_store.load(d.item), review.Context())
        choose(d.work, work)
        self.assertNotIn("МеткаРаботы", d.preview.text())
        d.care.setChecked(True)
        self.assertIn("МеткаРаботы", d.preview.text())
        self.assertNotIn("8 765,43", d.preview.text())
        d.cost.setChecked(True)
        self.assertIn("8 765,43", d.preview.text())
        d.save.click()
        self.assertEqual(review_store.load(d.item).previous, a.session_id)
        self.assertEqual(review_store.load(d.item).event, work)
        self.click("close")
        d = self.open_review()
        self.assertIn("При повторном чтении P0301 не получен", d.preview.text())
        self.assertEqual(d.work.currentData(), work)
        choose(d.work, None)
        d.save.click()
        self.assertIsNone(review_store.load(d.item).event)
        self.assertIn(work, Book().entries(key))
        self.click("close")
        self.w.extra("assistant", sid=b.session_id)
        self.settle()
        self.click("ask:Что изменилось?")
        self.assertIn("P0301", self.w.chats[b.session_id][-1][1])
        self.assertEqual(sent, self.dev.sent)
        self.assertEqual(len(self.sessions()), 2)
