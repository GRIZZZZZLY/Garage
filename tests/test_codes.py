"""D02, D05–D09. Справочник, история, отчёты и отказоустойчивость без Qt."""

from contextlib import closing, redirect_stdout
from dataclasses import replace
import hashlib
import io
import json
import sqlite3
from unittest.mock import patch

from garage import brief, codes, history
from garage.__main__ import main
from garage.capabilities import metadata
from garage.results import from_document
from garage.usb_report import session_data

if __package__:
    from .test_inspection import Base
else:
    from test_inspection import Base


class Reference(Base):
    def setUp(self):
        super().setUp()
        self.book = codes.catalog()

    def test_D02_overlap_and_priority(self):
        expected = {
            "P0133": "Медленный отклик датчика кислорода",
            "P0171": "Слишком бедная смесь в первом ряду цилиндров",
            "P0420": "Эффективность катализатора первого ряда ниже порога",
            "P0300": "Зарегистрированы пропуски воспламенения",
            **{
                f"P030{i}": f"Пропуски воспламенения в цилиндре {i}"
                for i in range(1, 5)
            },
        }
        self.assertEqual(len(self.book.entries), 9533)
        self.assertEqual(
            sum(bool(x.alternative) for x in self.book.entries.values()), 8
        )
        self.assertEqual(expected, codes.MEANINGS)
        for key, title in expected.items():
            (entry,) = self.book.search(key.lower())
            self.assertEqual(entry.title, title)
            self.assertIn(codes.SOURCES[key], entry.reference)
            self.assertIn("Garage 3.0", entry.reference)
            self.assertIn("OBDScanner", entry.alternative)
            self.assertEqual((entry.checks, entry.question), codes.MESSAGES[key][1:])
        self.assertEqual(
            [
                x.code for x in self.book.search("пропуски зажигания в цил. 1", 100)
            ].count("P0301"),
            1,
        )
        self.assertIn("герметичность", self.book.resolve("P0133").checks)
        self.assertIn("компрессия", self.book.resolve("P0301").advice)

    def test_D01_search_cli_and_limits(self):
        a = self.book.search("СТЕКЛОПОДЪЕМНИКА")
        self.assertTrue(a)
        self.assertEqual(a, self.book.search("Стеклоподъёмника"))
        self.assertEqual(
            self.book.search("датчик", 4),
            self.book.search("датчик", 2) + self.book.search("датчик", 2, 2),
        )
        self.assertEqual(self.book.search("x' OR 1=1 --"), ())
        self.assertEqual(self.book.search("p"), ())
        self.assertRaises(ValueError, self.book.search, "код", 101)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["codes", "p0700"]), 0)
        self.assertIn("Система управления КПП", out.getvalue())
        self.assertIn("OBDScanner", out.getvalue())
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_G25_D05_confirmed_only(self):
        a = codes.Profile("А", "ЭБУ-1", "S1", True)
        b = replace(a, family="Б")
        rules = {
            (p, "P1337"): codes.Definition(
                "P1337",
                "Пример " + p.family,
                "Учебная модель",
                "1",
                p.family,
                "manufacturer",
            )
            for p in (a, b)
        }
        for p in (a, b):
            entry = self.book.resolve("P1337", profile=p, rules=rules)
            self.assertEqual(entry.title, "Пример " + p.family)
        for p in (
            None,
            "А",
            replace(a, confirmed=False),
            replace(b, software="S2"),
            replace(a, controller=""),
        ):
            entry = self.book.resolve("P1337", profile=p, rules=rules)
            self.assertEqual((entry.code, entry.kind), ("P1337", "unknown"))
        self.assertEqual(self.book.resolve("P1337", profile=a).kind, "unknown")
        self.assertEqual(
            self.book.resolve("P0301", profile=a, rules=rules).title,
            codes.MEANINGS["P0301"],
        )

    def test_reserved_and_unknown(self):
        for key in ("P0000", "P0FFF"):
            (entry,) = self.book.search(key)
            self.assertEqual(entry.kind, "reserved")
            self.assertNotIn("Зарезервированная неисправность", entry.title)
        self.assertEqual(
            [x.code for x in self.book.entries.values() if x.kind == "reserved"],
            ["P0FFF"],
        )
        self.assertEqual(self.book.search("C1234")[0].kind, "unknown")

    def test_D06_addresses_status_and_frame(self):
        self.dev.responses["03"] = b"7E8 04 43 01 07 00\r7E9 04 43 01 07 00"
        self.dev.responses["07"] = b"7E8 04 47 01 07 00\r7E9 02 47 00"
        self.dev.responses["020200"] = b"7E8 05 42 02 00 07 00\r7E9 05 42 02 00 00 00"
        row = self.scan()
        item = history.catalog()[1][0]
        self.assertEqual(item.codes, ("P0700",))
        self.assertEqual(
            [(i.address, i.request, bool(i.freeze)) for i in item.result.issues],
            [("7E8", "03", True), ("7E8", "07", False), ("7E9", "03", False)],
        )
        for i in item.result.issues:
            self.assertEqual(i.saved, i.definition.summary)
            entry = metadata(row)["explanations"][i.address][i.request][i.code]
            self.assertEqual(entry["language"], "ru")
            self.assertEqual(entry["source"], "OBDScanner")
        for text in (
            brief.answer(item, "P0700"),
            brief.report(item),
            brief.report(item, True),
        ):
            self.assertEqual(text.count("Система управления КПП"), 3)
            self.assertEqual(text.count("90 °C · 45 км/ч"), 1)
        self.assertNotIn("explanations", session_data(row))

    def test_D08_missing_corrupt_schema_and_export(self):
        self.dev.responses["03"] = b"7E8 04 43 01 07 00\r7E9 02 43 00"
        row = self.scan()
        before = self.log.read_bytes()
        path = self.dir / "справка #1.sqlite3"
        for state in ("missing", "corrupt", "schema"):
            with self.subTest(state=state):
                digest = codes.SHA256
                if state == "corrupt":
                    path.write_bytes(b"bad header" + bytes(2420736 - 10))
                if state == "schema":
                    path.write_bytes(codes.REFERENCE.read_bytes())
                    with closing(sqlite3.connect(path)) as db:
                        db.execute("PRAGMA user_version=9")
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                with (
                    patch.object(codes, "REFERENCE", path),
                    patch.object(codes, "SHA256", digest),
                ):
                    book = codes.catalog()
                    self.assertEqual(book.warning, codes.UNAVAILABLE)
                    self.assertEqual(set(book.entries), set(codes.MEANINGS))
                    item = history.catalog()[1][0]
                    self.assertEqual(item.codes, ("P0700", "P0133"))
                    self.assertEqual(item.result.issues[0].title, codes.UNKNOWN)
                    for text in (
                        brief.report(item),
                        brief.report(item, True),
                        brief.answer(item, "Коды"),
                    ):
                        self.assertIn("Справочник недоступен", text)
                        self.assertIn("P0700", text)
                        self.assertIn("Медленный отклик", text)
                    self.export(row)
                    self.assertEqual(path.exists(), state != "missing")
        self.assertEqual(before, self.log.read_bytes())

    def test_D09_old_record_revision_and_raw_export(self):
        self.dev.responses["03"] = b"7E8 04 43 01 07 00\r7E9 02 43 00"
        row = self.scan()
        doc = session_data(row)
        before = self.log.read_bytes()
        record = history.catalog()[1][0]
        old = from_document(doc)
        self.assertEqual(record.result, old)
        self.assertEqual(old.issues[0].saved, "")
        self.assertIn("не сохранено", old.issues[0].provenance)
        revision = replace(
            self.book.resolve("P0700"), title="Иная редакция", revision="S2"
        )
        newer = replace(self.book, entries=self.book.entries | {"P0700": revision})
        with patch("garage.results.catalog", return_value=newer):
            report = brief.report(record)
            self.assertIn("Иная редакция", report)
            self.assertIn("При чтении · Система управления КПП", report)
            self.assertIn("af1ca44704", report)
        self.assertEqual(doc, session_data(self.sessions()[0]))
        self.assertEqual(before, self.log.read_bytes())
        self.assertNotIn("explanations", json.dumps(doc))
