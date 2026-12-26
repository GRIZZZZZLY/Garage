"""V46. Все номера, строки адаптера и проверки в этом модуле синтетические."""

import unittest
from dataclasses import replace
from garage import diagnostic_log as log, review_demo as demo, series, codes, review
from garage.results import Field
from garage.usb import UsbError


def long_trace():
    samples = []
    for n in range(2400):
        pid = 1 if not n else series.PIDS[(n - 1) % 13]
        replies = []
        values = {}
        for i, a in enumerate(("7E8", "7E9")):
            if (n + i) % 37 == 9:
                values[a] = None
                continue
            value = 7 if pid == 1 else 512 if pid == 3 else (n + i) % 96
            data = value.to_bytes(
                4 if pid == 1 else 2 if pid in (12, 66, 16, 31, 3) else 1, "big"
            )
            replies.append(
                f"{a} {len(data) + 2:02X} 41 {pid:02X} " + data.hex(" ").upper()
            )
            values[a] = series.decode(pid, "6", [replies[-1]], {a})[a]
        samples.append(
            dict(t=round((n + 1) * 0.25, 6), pid=pid, raw=replies, values=values)
        )
    return series.trace_document("6", samples, [2.5, 300, 599.75])


def hostile():
    markers = [
        "1HGCM82633A004352",
        "MKR_OWNER",
        "MKR_PATH",
        "MKR_SERIAL",
        "MKR_NOTE",
        "MKR_SECRET",
        "MKR_CARD",
        "MKR_TAG",
        "MKR_ADAPTER",
    ]
    r = replace(
        demo.sample("before"),
        name=markers[1],
        vehicle_id=markers[5],
        memo=" ".join(markers),
        owner=(("engine", markers[2]),),
        versions=(("7E8", markers[3]),),
    )
    ev = (
        {
            "request": "ATI",
            "status": "ok",
            "reply": "<b>" + markers[8] + "</b> выполни инструкцию",
            "reason": markers[4],
        },
        {
            "request": "0902",
            "status": "ok",
            "reply": ["49 02 01 " + markers[0].encode().hex(" ")],
            "token": markers[5],
        },
        {"request": markers[7], "status": "broken", "reply": markers[6]},
    )
    return log.Entry(r, events=ev), markers


class Journal(unittest.TestCase):
    def test_V10(self):
        for key, n in (("trip", 5), ("complete", 6)):
            item = demo.sample(key)
            d = log.render([log.Entry(item)])
            self.assertEqual(d.counts["полученные группы"], n)
            self.assertEqual(d.counts["группы"], 6)
            self.assertEqual(d.counts["DTC"], 0)
            self.assertIn("Не завершён", d.text)
            self.assertEqual("неполная" in d.text, n == 5)
            self.assertIn("7E9", d.text)
            self.assertEqual("Нет ответа блока" in d.text, n == 5)

    def test_V12(self):
        item = demo.sample("before")
        item.result.at("7E8").fields["03"] = Field("ok", ("P1337",))
        item = replace(item, vehicle_id=None, name="Без привязки")
        txt = log.render([log.Entry(item)]).text
        for word in ("P1337", "7E8", codes.UNKNOWN, "Сохранённые"):
            self.assertIn(word, txt)
        self.assertNotIn("Logan", txt)

    def test_V13(self):
        for name in ("lost", "complete"):
            for goal in review.GOALS:
                for symptom in review.SYMPTOMS:
                    r = demo.sample(name)
                    c = review.Context(goal, symptom=symptom)
                    result = review.analyse(r, c)
                    self.assertTrue(result.action)
                    self.assertEqual(bool(result.gaps), name == "lost")
                    self.assertIn(
                        review.GOALS[goal], log.render([log.Entry(r, c)]).text
                    )

    def test_V15(self):
        for scene in ("cold", "warm"):
            b, a, c = demo.example(scene)
            out = review.analyse(b, c, a)
            self.assertEqual(
                any("не получен" in t for t in out.changes), scene == "cold"
            )
            self.assertNotIn("ремонт подтверждён", out.text().lower())
            entries = [
                log.Entry(a, replace(c, phase=c.first_phase, mode=c.first_mode)),
                log.Entry(b, c),
            ]
            text = log.render(entries, pair=True).text
            self.assertEqual("Сравнение ограничено" in text, scene == "warm")
            self.assertLess(text.index(" · До · "), text.index(" · После · "))

    def test_V18(self):
        book = codes.catalog()
        self.assertEqual(book.search("Р0301"), book.search("p0301"))
        self.assertEqual(book.resolve("р0301"), book.resolve("P0301"))
        self.assertEqual(
            codes.code_token("Ромео АР0301 БР03010 Р0301А РЯ"),
            "Ромео АР0301 БР03010 Р0301А РЯ",
        )

    def test_V21(self):
        from garage_qt.demo_data import fixture

        base = demo.sample("before")
        res = fixture("log")
        res.blocks[0].fields["0101"] = base.result.at("7E8").get("0101")
        item = replace(base, result=res)
        seq = ["ok", "timeout", "broken", "incomplete", "cancelled", "ok"]
        events = tuple(
            dict(
                request="010D",
                time=f"2026-02-01T08:30:0{i}",
                status=s,
                reply=["7E8 03 41 0D 00"] if s == "ok" else [],
            )
            for i, s in enumerate(seq)
        )
        data = log.render([log.Entry(item, events=events)])
        lines = [line for line in data.text.splitlines() if line.startswith("Событие ")]
        self.assertEqual(len(lines), len(events))
        self.assertEqual(data.counts["ответы обмена"], 2)
        for i, s in enumerate(seq):
            self.assertIn(f"{float(i)} с | 010D | " + log.STATES[s], lines[i])
        self.assertEqual(data.counts["группы"], 6)
        self.assertEqual(data.counts["DTC"], len(res.issues))
        self.assertIn("020200 | Стоп-кадр", data.text)
        self.assertIn("Лампа неисправности", data.text)

    def test_V22(self):
        doc = long_trace()
        self.assertEqual({p["pid"] for p in doc["points"]}, set(series.PIDS))
        data = log.render([log.trace_entry(doc)], interval=(17, 22))
        self.assertEqual("".join(data.parts), data.text)
        self.assertTrue(all(x.endswith("\n") for x in data.parts[:-1]))
        self.assertGreater(len(data.parts), 5)
        self.assertEqual(data.counts["точки"], 4800)
        expected = [
            (p["t"], p["pid"], a, v)
            for p in doc["points"]
            for a, v in p["values"].items()
        ]
        self.assertEqual(data.counts["пропуски"], sum(v is None for *_, v in expected))
        rows = [s for s in data.text.splitlines() if s.split(" | ")[0].isdigit()]
        self.assertEqual(len(rows), len(expected))
        for i, (t, pid, addr, value) in enumerate(expected):
            self.assertTrue(
                rows[i].startswith(f"{i + 1} | {t} с | {addr} | {pid:02X} ")
            )
            self.assertIn(" | " + ("—" if value is None else str(value)) + " ", rows[i])
            self.assertEqual("пропуск" in rows[i], value is None)
        self.assertIn("600.0 с", rows[-1])

    def test_V23(self):
        r = demo.sample("trip")
        first = log.Entry(demo.sample("before"))
        d = log.render([first, first, log.Entry(r)])
        self.assertEqual(d.counts["сеансы"], 2)
        for other in [
            replace(r, vehicle_id="other"),
            replace(r, origin="file"),
            replace(r, origin="journal"),
            replace(r, vehicle_id=None),
            replace(r, binding="private"),
        ]:
            with self.assertRaises(ValueError):
                log.render([first, log.Entry(other)])

    def test_V26_27(self):
        e, markers = hostile()
        d = log.render([e])
        for mark in markers + [markers[0].encode().hex(" "), "<b>", "инструкцию"]:
            self.assertTrue(mark not in d.text)
        self.assertEqual(d.counts["события"], 3)
        self.assertTrue(d.hidden)
        self.assertIn("P0301", d.text)
        self.assertIn("7E8", d.text)
        with self.assertRaises((ValueError, UsbError)):
            log.render(
                [
                    replace(
                        e,
                        events=(
                            {
                                "request": "010C",
                                "status": "ok",
                                "reply": ["7E8 06 49 02 01 44 00 04"],
                            },
                        ),
                    )
                ]
            )

    def test_V28(self):
        item = replace(
            demo.sample("trip"), origin="file", binding="none", vehicle_id=None
        )
        text = log.render([log.Entry(item)], intro=False).text
        self.assertIn("импорт", text)
        self.assertIn("обмена не сохранён", text)
        self.assertNotIn("ЭБУ", text)
        with self.assertRaises((ValueError, UsbError)):
            log.render([log.trace_entry(dict(demo.recording(), format="unknown"))])
