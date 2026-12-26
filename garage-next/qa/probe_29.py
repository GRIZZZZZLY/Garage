"""Офлайн-проверка исходной версии. Запускать только из комплекта внутри Garage."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


def main():
    if not all(
        (ROOT / p).is_file()
        for p in ("Garage.pyw", "qa/offline.py", "tests/test_identify.py", "garage/engine.py")
    ):
        raise SystemExit("Поместите папку garage-next рядом с Garage.pyw.")
    sys.path[:1] = [str(ROOT), str(ROOT / "tests")]
    from qa.offline import install

    install()
    from garage import __version__
    if __version__ != "2.9":
        raise SystemExit("Сценарий фиксирует только исходную версию 2.9. Используйте её отдельную копию.")
    from garage import engine, history, identity
    from test_identify import Identity, A, B

    class Probe(Identity):
        """В папке tests уже есть подмена USB, синтетические VIN и временный журнал."""

        def test_partial(self):
            self.dev.responses.update({
                "03": b"7E8 04 43 01 04 20\r7E9 02 43 00",
                "07": b"7E8 02 47 00",
                "020200": b"7E8 05 42 02 00 04 20\r7E9 05 42 02 00 00 00",
            })
            current = self.read(A)
            self.assertIsNone(current.profile)
            self.assertIsNone(current.match.vehicle)
            self.assertEqual(current.status, "partial")
            readback = history.catalog()[1][0].result
            self.assertEqual(readback.at("7E9").get("07").status, "missing")
            self.assertEqual(readback.at("7E8").get("07").status, "empty")
            self.assertEqual([x.code for x in readback.issues], ["P0420"])
            issue = readback.issues[0]
            self.assertTrue(issue.freeze)
            self.assertFalse(self.dev.is_open)
            print("2.9 | 7E8 |", issue.code, "|", issue.title, flush=True)
            print("2.9 | 7E9 | Нет ответа по 07 | Сеанс частичный", flush=True)

        def test_recognition(self):
            a = self.read(A)
            first = identity.attach(a.session_id, a.match, "Учебное авто")
            b = self.read(B)
            self.assertIsNone(b.match.vehicle)
            other = identity.attach(b.session_id, b.match, "Учебное авто")
            self.assertNotEqual(first, other)
            self.driver.ports.return_value[0].device = "COM2"
            self.assertEqual(self.read(A, port="COM2").match.vehicle, first)
            self.assertIsNone(self.read(None, port="COM2").match.vehicle)
            self.assertFalse(self.dev.is_open)

        def test_read_without_identity(self):
            session = engine.read_vehicle(
                "COM12", 38400,
                confirmed=True, vehicle_confirmed=True, basic_confirmed=True, remember=False,
            )
            self.assertIsNone(session.profile)
            self.assertIsNone(session.match)
            self.assertNotIn("0900", self.dev.sent)
            self.assertNotIn("0902", self.dev.sent)
            self.assertNotIn("04", self.dev.sent)
            self.assertFalse(self.dev.is_open)

    names = ("test_partial", "test_recognition", "test_read_without_identity")
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(Probe(n) for n in names))
    return 0 if result.wasSuccessful() and not result.skipped else 1


if __name__ == "__main__":
    raise SystemExit(main())
