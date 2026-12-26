from dataclasses import replace
import unittest
from garage import review as m, review_demo as demo, brief
from garage.results import Field
from garage.service import Job


class TestReview(unittest.TestCase):
    def test_scoped_missing(self):
        r = demo.sample("trip")
        a = replace(demo.sample("complete"), started="2025-01-02T00:00:00")
        a.result.at("7E8").fields["03"] = Field("ok", ("P0420",))
        a.result.at("7E9").fields["07"] = Field("ok", ("P0301",))
        c = m.Context("trip", "cold", "idle", first_phase="cold", first_mode="idle")
        out = m.analyse(r, c, a)
        self.assertIn("При повторном чтении P0420 не получен", out.text())
        self.assertNotIn("P0301 не получен", out.text())
        self.assertIn("ПО неизвестно", out.text(True))
        for q in m.QUESTIONS:
            self.assertTrue(out.text(question=q).startswith(out.heading))
        self.assertNotIn(
            "не ответил по ожидающим", m.analyse(demo.sample("complete"), c).text()
        )

    def test_transition(self):
        r, a, c = demo.example("cold")
        r.result.at("7E8").fields["07"] = Field("ok", ("P0301",))
        text = m.analyse(r, c, a).text()
        self.assertIn("7E8/07 · P0301 · Появился", text)
        self.assertIn("7E8/03 · При повторном чтении P0301 не получен", text)
        self.assertNotIn("исчез", text)

    def test_boundaries(self):
        r, a, c = demo.example("cold")
        for r2 in (
            replace(r, vehicle_id=None),
            replace(r, protocol="7"),
            replace(r, source="usb"),
            replace(r, started=a.started),
            replace(r, origin="journal"),
        ):
            out = m.analyse(r2, c, a)
            self.assertTrue(out.reason)
            self.assertFalse(out.previous)
            self.assertFalse(out.changes)
        out = m.analyse(
            replace(r, versions=(("7E8", "2"),)),
            c,
            replace(a, versions=(("7E8", "1"),)),
        )
        self.assertIn("версии ПО", out.reason)
        self.assertNotIn("При повторном", out.text())

    def test_states(self):
        for state in (
            "missing",
            "nodata",
            "unsupported",
            "cancelled",
            "broken",
            "skipped",
            "timeout",
        ):
            r, a, c = demo.example("cold")
            r.result.at("7E8").fields["03"] = Field(state)
            out = m.analyse(r, c, a)
            self.assertTrue(out.gaps)
            self.assertNotIn("При повторном чтении P0301", out.text())
            self.assertIn(Field(state).text, out.text(True))

    def test_symptoms(self):
        doc = demo.recording()
        for symptom in m.SYMPTOMS:
            with self.subTest(symptom=symptom):
                r = demo.sample("before")
                c = m.Context("symptom", symptom=symptom, mark=5.1)
                full = m.analyse(r, c, doc=doc)
                self.assertIn(m.SYMPTOMS[symptom][0], full.text())
                if symptom == "lamp":
                    self.assertIn("Лампа неисправности выключена", full.text())
                    self.assertIn("P0301", full.text())
                else:
                    self.assertIn("Гц", full.text())
                r.result.at("7E8").fields.clear()
                missing = m.analyse(r, replace(c, mark=None))
                self.assertTrue(missing.limits)
                self.assertNotEqual(full.text(), missing.text())
                self.assertNotIn("Гц", missing.text())
                if symptom == "start":
                    self.assertIn("Запуск не попал в запись", missing.text())
        self.assertIn(
            "В момент отметки данных нет",
            m.at_mark([(2, 811), (4, None), (9, 902)], 12, 5),
        )
        self.assertIn("5 с", m.at_mark([(5, 20)], 5, 5))

    def test_private(self):
        secret = "A" * 17
        r = replace(demo.sample("trip"), memo="ТекстБлока " + secret + " " + ("f" * 64))
        job = Job("Событие", "2024-01-02", 1, "ТО", 123456, "ЕщёЗаметка")
        for shop in (True, False):
            for notes in (True, False):
                for cost in (True, False):
                    text = brief.report(r, shop, notes, [job], expenses=cost)
                    self.assertEqual("ТекстБлока" in text, notes)
                    self.assertEqual(job.cost in text, cost)
                    self.assertNotIn(secret, text)
                    self.assertNotIn("f" * 64, text)
