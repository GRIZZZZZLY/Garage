"""Автономные правила паспорта 3.2. Только тестовые идентификаторы."""

import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from garage import passport as p, history, identity
from garage.usb import UsbError

if __package__:
    from .test_identify import packets
    from .test_inspection import Base
else:
    from test_identify import packets
    from test_inspection import Base


def decode(raw):
    return p.fields({"fields": list(p.identify(raw))})


class Reference(TestCase):
    def test_logan(self):
        for vds in ("4SRAV4", "4SRAVE", "4SRAT4", "4SRATB", "4SRAY4"):
            vin = ("X7L" + vds + "50123456").encode()
            rows = decode(vin)
            self.assertEqual(
                p.title({"fields": list(rows.values())}), "Renault Logan II (L52)"
            )
            self.assertNotIn("year", rows)
            self.assertNotIn("model_year", rows)
            self.assertIsNone(rows["engine"]["value"])
            self.assertIn("K7M", rows["engine"]["options"])
            self.assertNotIn(vin.decode(), json.dumps(rows))
        self.assertNotIn("model", decode(b"X7L5SRAV450123456"))

    def test_model_year(self):
        for vin, year, generation in (
            (b"XTA11183080123456", "2008", "I"),
            (b"XTA219410H0123456", "2017", "II"),
        ):
            rows = decode(vin)
            self.assertEqual(rows["generation"]["value"], generation)
            self.assertEqual(rows["model_year"]["value"], year)
            self.assertNotIn("produced", rows)
            self.assertNotIn("year", rows)
            self.assertNotIn("trim", rows)
        self.assertNotIn("model", decode(b"XTA219410K0123456"))
        self.assertNotIn("model", decode(b"XTA21941000123456"))

    def test_wmi_never_selects_model(self):
        self.assertEqual(set(decode(b"WVWZZZ99912345678")), {"manufacturer"})
        for value in (b"XTA", b"X" * 17, b"TESTCAR0000000123", b"XTA219210I0123456"):
            self.assertFalse(decode(value))

    def test_vpic(self):
        raw = b"1HGCM82633A004352"
        rows = decode(raw)
        self.assertEqual(rows["model_year"]["value"], "2003")
        self.assertEqual(rows["model"]["value"], "Accord")
        self.assertEqual(rows["make"]["value"], "Honda")
        self.assertEqual(rows["engine"]["value"], "J30A4")
        self.assertIn("США", rows["engine"]["evidence"])
        self.assertNotIn("model", decode(raw[:-1] + b"0"))
        self.assertNotIn("generation", rows)

    def test_ambiguity(self):
        import sqlite3
        from contextlib import closing

        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                CREATE TABLE link(prefix,manufacturer,type,makes,schema_id,first,last);
                CREATE TABLE fact(schema_id,mask,kind,value,makes,rule);
                INSERT INTO link VALUES ('1HG','Maker',2,'Brand',1,2000,2005),('1HG','Maker',2,'Brand',2,2000,2005);
                INSERT INTO fact VALUES (1,'C.M',28,'Alpha','Brand',1),(2,'C.M',28,'Beta','Brand',2),(1,'C.M',18,'E1','',3);
            """)
            fields = {f["key"]: f for f in p._us(db, "1HGCM82633A004352")}
            self.assertEqual(fields["manufacturer"]["value"], "Maker")
            self.assertEqual(fields["model"]["options"], ["Alpha", "Beta"])
            self.assertIsNone(fields["engine"]["value"])

    def test_catalogue(self):
        rows, missing = p.choices()
        self.assertFalse(missing)
        self.assertGreaterEqual(len(rows), 35160)
        options = p.suggest(rows, "renault", "LOGAN", "2019")
        self.assertIn("Logan", options["model"])
        self.assertIn("2 (L52)", options["generation"])
        self.assertIn("H4M", options["engine"])
        self.assertNotIn("K7J", options["engine"])

    def test_conflicting_responses(self):
        a, b = b"XTA219210G0123456", b"X7L4SRAV450123456"
        self.assertIsNone(
            identity.decode(packets(a) + packets(b, "7E9"), "6", {"7E8", "7E9"})
        )


class Storage(Base):
    def test_missing_and_damaged(self):
        with (
            patch.object(p, "ROOT", Path(self.dir)),
            patch.object(p.codes, "REFERENCE", Path(self.dir) / "damaged"),
        ):
            for damaged in (False, True):
                if damaged:
                    for name in (*p.DIGESTS, "damaged"):
                        (p.ROOT / name).write_bytes(b"bad")
                self.assertEqual(decode(b"1HGCM82633A004352"), {})
                self.assertEqual(
                    decode(b"XTA219210G0123456")["model"]["value"], "Kalina"
                )
                rows, missing = p.choices()
                self.assertFalse(rows)
                self.assertEqual(len(missing), 4)

    def test_years_and_card(self):
        key = history.save_card(
            name="Моя машина",
            make="Марка",
            generation="II",
            produced="2015-11-05",
            model_year="2016",
        )
        car = history.catalog()[0][key]
        self.assertEqual(car.year, "2015")
        self.assertEqual(car.model_year, "2016")
        with self.assertRaises(UsbError):
            history.save_card(key, name="Другая", produced="2015-02-29")
        with self.assertRaises(UsbError):
            history.save_card(key, name="Другая", year="2016")
        self.assertEqual(history.catalog()[0][key], car)
        history.save_card(key, name="Машина", year="2015")
        self.assertEqual(history.catalog()[0][key].generation, "II")
