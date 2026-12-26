import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

from catalog import open_catalog, dtc, manufacturer, vehicles, parameter, search


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.ctx = open_catalog()
        self.db = self.ctx.__enter__()
        self.addCleanup(self.ctx.__exit__, None, None, None)

    def test_integrity(self):
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_read_only(self):
        self.assertEqual(self.db.execute("PRAGMA query_only").fetchone()[0], 1)
        with self.assertRaises(sqlite3.OperationalError):
            self.db.execute("CREATE TABLE forbidden (x)")

    def test_counts(self):
        for table, n in {"dtc":9533, "vehicle_hint":273, "wmi":920, "pid_ref":132, "notice":3}.items():
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], n)
        self.assertEqual(self.db.execute("SELECT COUNT(DISTINCT make) FROM vehicle_hint").fetchone()[0], 34)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM vehicle_hint WHERE upstream_verified=1").fetchone()[0], 12)

    def test_sources(self):
        root = Path(__file__).resolve().parent
        locked = {(r["repo"], r["path"]):r for r in json.loads((root / "sources.lock.json").read_text("utf-8"))}
        for row in self.db.execute("SELECT * FROM source"):
            info = locked[row["repository"],row["path"]]
            self.assertEqual((row["sha256"],row["revision"]), (info["sha256"],info["commit"]))
        for row in self.db.execute("SELECT * FROM notice"):
            name = row["name"]
            path = "LICENSE-DATA" if name.endswith("/OBDex") else "LICENSE"
            self.assertEqual(hashlib.sha256(row["body"].encode()).hexdigest(), locked[name,path]["sha256"])

    def test_codes(self):
        for key, word in (("p0301","пропуски"),("P0420","катализатора"),("P0133","отклик"),("U0100","связи")):
            self.assertIn(word, dtc(self.db,key)["title_ru"].lower())

    def test_russian_search(self):
        rows = search(self.db, "пРОпуСКи", limit=100)
        self.assertIn("P0301", [row["code"] for row in rows])
        self.assertLessEqual(len(search(self.db, "датчик", limit=3)), 3)
        self.assertEqual(search(self.db, "тестовое предложение-пример"), [])

    def test_unknown_and_malformed(self):
        for key in ("P1337","P0000","C1234"):
            self.assertIsNone(dtc(self.db, key))
        with self.assertRaises(ValueError):
            dtc(self.db, "ERROR")
        self.assertEqual(vehicles(self.db, "x' OR 1=1 --"), [])

    def test_cars_are_hints(self):
        lada = vehicles(self.db,"Калина")
        logan = vehicles(self.db,"logan")
        self.assertEqual([x["generation"] for x in lada], ["1117/1118/1119","2192/2194"])
        self.assertEqual([x["generation"] for x in logan], ["1 (L90)","2 (L52)"])
        self.assertFalse(any(x["upstream_verified"] for x in lada+logan))

    def test_wmi_only(self):
        self.assertEqual(manufacturer(self.db,"xta")["manufacturer_hint"],"AVTOVAZ")
        self.assertIn("RENAULT",manufacturer(self.db,"X7L")["manufacturer_hint"])
        with self.assertRaises(ValueError):
            manufacturer(self.db,"XTA"+"0"*14)
        self.assertIsNone(manufacturer(self.db, "000"))

    def test_parameter_metadata(self):
        self.assertEqual(parameter(self.db, "01","0c")["unit"],"rpm")
        self.assertEqual(parameter(self.db, "01","05")["unit"],"°C")
        self.assertIn("VIN", parameter(self.db,"09","02")["title_en"])
        self.assertIsNone(parameter(self.db, "04","00"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM pid_ref WHERE mode='09'").fetchone()[0],13)

    def test_only_reference_tables(self):
        tables = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(tables, {"notice","source","vehicle_hint","wmi","pid_ref","dtc"})


if __name__ == "__main__":
    unittest.main()
