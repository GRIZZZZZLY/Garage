from dataclasses import replace
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch
import json
from garage import catalog as m, review_demo
from garage.transports import ModelChannel
from garage.usb import UsbError


class Catalog(unittest.TestCase):
    def setUp(self):
        self.path = (
            Path(
                self.enterContext(
                    tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
                )
            )
            / "catalog.sqlite3"
        )
        self.lib = m.Library(self.path)
        self.units = m.examples()
        self.body = self.units["s1"]
        self.raw = m.bundled()
        self.pkg = m.parse(self.raw)

    def test_g33(self):
        self.assertEqual(self.lib.current(), m.Package())
        self.assertFalse(self.path.exists())
        self.lib.install(self.raw)
        self.assertEqual(self.lib.current(), self.pkg)
        self.assertTrue(m.matching(self.pkg, self.body))
        self.assertFalse(m.matching(self.pkg, replace(self.body, source="usb")))
        self.lib.rollback()
        self.assertEqual(m.cards(self.lib.current(), self.body)[0].state, m.UNKNOWN)
        self.assertTrue(review_demo.sample("before").codes)

    def test_g34(self):
        self.lib.install(self.raw)
        for data in (
            b"",
            self.raw[:100],
            self.raw.replace(b"4.0", b"5.0"),
            self.raw.replace(b"S1", b"S2"),
            self.raw.replace(b'"MIT"', b'"MIT","command":"04"'),
        ):
            with self.assertRaises(UsbError):
                self.lib.install(data)
            self.assertEqual(self.lib.current(), self.pkg)
        with patch.object(m, "__version__", "4.1"), self.assertRaises(UsbError):
            self.lib.install(self.raw)
        self.assertEqual(self.lib.current(), self.pkg)

    def test_g35(self):
        for method in ("usb", "spp", "ble"):
            cancel = Event()
            model = ModelChannel(
                method, {"010C": b"7E8 04 41 0C 17 70", "0105": None}, cancel
            )
            ticket = model.open()
            model.write(b"010C\r")
            self.assertIn(b"17 70", model.read(64))
            model.write(b"0105\r")
            self.assertFalse(model.read(64))
            model.close()
            with self.assertRaises(UsbError):
                model.read(1)
            model.open()
            self.assertFalse(model.notify(ticket, b"old"))
            with self.assertRaises(UsbError):
                model.write(b"04\r")
            cancel.set()
            with self.assertRaises(UsbError):
                model.write(b"010C\r")
            model.close()
            self.assertFalse(model.opened)
            if method != "usb":
                self.assertTrue(
                    m.limitation(
                        self.body, m.Link(method), m.matching(self.pkg, self.body)[0]
                    )
                )

    def test_g36(self):
        for key in ("logan", "cluster", "body"):
            self.assertEqual(len(m.matching(self.pkg, self.units[key])), 1)
        for key in ("logan2", "replaced", "no", "conflict"):
            self.assertFalse(m.matching(self.pkg, self.units[key]))
        for field in m.IDENTITY:
            self.assertFalse(
                m.matching(self.pkg, replace(self.units["logan"], **{field: "другое"}))
            )

    def test_g37(self):
        for key in ("ambiguous", "generic"):
            self.assertFalse(m.matching(self.pkg, self.units[key]))
        can = m.Link(buses=("CAN",))
        self.assertTrue(m.cards(self.pkg, self.units["can"], can)[0].readable)
        old = self.units["old"]
        self.assertIn("линию K-Line", m.cards(self.pkg, old, can)[0].result)
        self.assertIn(
            "протокол 5", m.cards(self.pkg, old, m.Link(protocols=("6",)))[0].result
        )
        self.assertTrue(m.cards(self.pkg, old)[0].readable)

    def test_g38(self):
        self.assertFalse(self.lib.notice(self.body))
        self.lib.install(self.raw)
        self.assertIn("появилась 1 функция", self.lib.notice(self.body))
        self.assertFalse(self.lib.notice(self.units["s2"]))
        self.assertIn("Требуется проверка", m.cards(self.pkg, self.body)[0].result)
        self.assertFalse(self.lib.history(self.body))
        self.assertIn(
            "Освещение при выходе", m.changes(m.Package(), self.pkg, self.body)[0]
        )
        self.assertIn(
            "повторная идентификация",
            m.cards(self.pkg, self.units["incomplete"])[0].result,
        )
        self.assertTrue(self.lib.notice(replace(self.body, vehicle="lab-02")))

    def sample(self, val):
        return m.read_model(
            self.pkg, self.body, m.Link(), True, lambda: self.body, lambda _: val
        )

    def test_g39(self):
        self.lib.install(self.raw)
        self.lib.notice(self.body)
        data = self.sample(False)
        self.lib.save(data)
        lib = m.Library(self.path)
        self.assertFalse(lib.notice(self.body))
        lib.rollback()
        self.assertEqual(lib.history(self.body)[1], data)
        self.assertNotIn(
            "Выключено", m.cards(lib.current(), self.body, snapshot=data)[0].result
        )
        lib.install(self.raw)
        self.assertFalse(lib.notice(self.body))

    def test_g40(self):
        off = self.sample(False)
        no = self.sample(None)
        self.assertIn(
            "Прочитано · Выключено",
            m.cards(self.pkg, self.body, snapshot=off)[0].result,
        )
        self.assertIn("Нет ответа", m.cards(self.pkg, self.body, snapshot=no)[0].result)
        self.assertIn("Нет трактовки", m.snapshot_text(self.sample(0)))
        self.assertIn("Отличается", m.compare_snapshots(off, self.sample(True)))
        self.assertIn("Недостаточно", m.compare_snapshots(off, no))
        with self.assertRaises(UsbError):
            m.compare_snapshots(off, dict(no, target="other"))

    def test_g41(self):
        fetch = Mock()
        for u, consent, current in (
            ("s1", True, "s2"),
            ("equipment", True, "equipment"),
            ("s1", False, "s1"),
            ("s2", True, "s2"),
        ):
            with self.assertRaises(UsbError):
                m.read_model(
                    self.pkg,
                    self.units[u],
                    m.Link(),
                    consent,
                    lambda: self.units[current],
                    fetch,
                )
        fetch.assert_not_called()

    def test_dynamic(self):
        base = m.matching(self.pkg, self.body)[0]
        many = replace(
            self.pkg, rows=tuple(dict(base, id=str(i), title=str(i)) for i in range(20))
        )
        self.assertEqual(
            [x.key for x in m.cards(many, self.body)], [str(i) for i in range(20)]
        )

    def test_inventory(self):
        after, first, _ = review_demo.example("warm")
        first = replace(first, versions=(("7E8", "S1"),))
        after = replace(after, versions=(("7E8", "S2"),), memo="secret")
        self.assertIn("отличаются", next(m.inventory(after, first))[-1])
        self.assertIn(
            "Нет данных", next(m.inventory(after, replace(first, vehicle_id=None)))[-1]
        )
        text = json.dumps(m.anonymous(after))
        for word in ("secret", "S2", after.started, after.vehicle_id, after.session_id):
            self.assertNotIn(word, text)
