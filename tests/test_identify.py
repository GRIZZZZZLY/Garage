"""Модель режима 09. Только вымышленные строки, без устройств."""

from threading import Event
from garage import engine, identity, engine_log, history
from garage.usb import UsbError, CloseError
from garage.usb_report import session_data

if __package__:
    from .test_inspection import Base
else:
    from test_inspection import Base

A = b"TESTCAR0000000123"
B = b"TESTCAR1000000123"


def packets(value, address="7E8"):
    data = b"\x49\x02\x01" + value
    rows = [b"\x10\x14" + data[:6], b"\x21" + data[6:13], b"\x22" + data[13:]]
    return [address + " " + row.hex(" ").upper() for row in rows]


class Identity(Base):
    def read(self, vin=A, port="COM12", **kw):
        self.dev.responses["0900"] = b"7E8 06 49 00 40 00 00 00"
        self.dev.responses["0902"] = (
            b"NO DATA" if vin is None else "\r".join(packets(vin)).encode()
        )
        return engine.read_vehicle(
            port,
            38400,
            confirmed=True,
            vehicle_confirmed=True,
            basic_confirmed=True,
            remember=True,
            **kw,
        )

    def test_a_b_a_and_new_port(self):
        a = self.read()
        key = identity.attach(a.session_id, a.match, "Одинаковое имя")
        b = self.read(B)
        self.assertIsNone(b.match.vehicle)
        self.assertNotEqual(
            key, identity.attach(b.session_id, b.match, "Одинаковое имя")
        )
        self.assertEqual(self.read().match.vehicle, key)
        self.driver.ports.return_value[0].device = "COM2"
        result = self.read(port="COM2")
        self.assertEqual(result.match.vehicle, key)
        row = engine_log.exact_session(result.session_id)
        self.assertEqual(row["method"], "vin")
        self.assertEqual(history.catalog()[1][0].vehicle_id, key)
        for doc in (
            repr(result),
            str(result.events),
            str(dict(row)),
            str(session_data(row)),
        ):
            for token in (
                A.decode(),
                A.hex(),
                A[-7:].hex(" "),
                a.match.token.hex(),
                "0902",
            ):
                self.assertNotIn(token.upper(), doc.upper())
        identity.forget(key)
        self.assertIsNone(self.read(port="COM2").match.vehicle)
        self.assertEqual(engine_log.exact_session(a.session_id)["vehicle_id"], key)

    def test_key_loss(self):
        a = self.read()
        identity.attach(a.session_id, a.match, "Автомобиль")
        (self.dir / "garage-vin.key").unlink()
        session = self.read()
        self.assertIsNone(session.match.token)
        self.assertIn("P0301", session.summary())
        self.assertFalse((self.dir / "garage-vin.key").exists())

    def test_no_consent_or_private(self):
        with self.assertRaises(UsbError):
            engine.read_vehicle("COM12", 38400, remember=True)
        self.load.assert_not_called()
        engine.read_vehicle(
            "COM12", 38400, confirmed=True, vehicle_confirmed=True, basic_confirmed=True
        )
        self.assertNotIn("0900", self.dev.sent)
        self.assertIsNone(self.sessions()[0]["profile"])
        self.assertIsNone(self.read(None).match.vehicle)
        self.assertIn("P0301", self.read(b"I" * 17).summary())
        self.dev.responses["0900"] = b"NO DATA"
        self.dev.sent.clear()
        engine.read_vehicle(
            "COM12",
            38400,
            confirmed=True,
            vehicle_confirmed=True,
            basic_confirmed=True,
            remember=True,
        )
        self.assertNotIn("0902", self.dev.sent)

    def test_frame_boundaries(self):
        for addr, proto in (("7E8", "6"), ("18DAF110", "7")):
            rows = packets(A, addr)
            self.assertEqual(identity.decode(rows, proto, {addr}), A)
            for bad in (
                rows[:-1],
                rows[::-1],
                rows + rows,
                [rows[0].replace("49 02", "49 03"), *rows[1:]],
                packets(A[:-1], addr),
            ):
                with self.assertRaises(UsbError):
                    identity.decode(bad, proto, {addr})
        x, y = packets(A), packets(B, "7E9")
        self.assertIsNone(
            identity.decode(
                [v for pair in zip(x, y) for v in pair], "6", {"7E8", "7E9"}
            )
        )
        with self.assertRaises(UsbError):
            identity.decode(x[:1] + y[1:], "6", {"7E8", "7E9"})

    def test_kline(self):
        for prefix, proto in ((b"\x48\x6b", "3"), (b"\x87\xf1", "5")):
            rows = []
            for i in range(5):
                data = (
                    prefix
                    + b"\x10\x49\x02"
                    + bytes([i + 1])
                    + (bytes(3) + A)[i * 4 : i * 4 + 4]
                )
                rows.append((data + bytes([sum(data) & 255])).hex(" ").upper())
            self.assertEqual(identity.decode(rows, proto, {"10"}), A)
            with self.assertRaises(UsbError):
                identity.decode(rows[::-1], proto, {"10"})

    def test_cancel_disconnect_and_close(self):
        stop = Event()
        self.dev.on_read = lambda: stop.set() if self.dev.sent[-1] == "0902" else None
        with self.assertRaises(UsbError):
            self.read(cancel=stop)
        self.assertFalse(self.dev.is_open)
        self.assertNotIn("010C", self.dev.sent)

        def unplug():
            if self.dev.sent[-1] == "0902":
                raise OSError("private")

        self.dev.on_read = unplug
        with self.assertRaises(UsbError):
            self.read()
        self.dev.on_read = None
        self.dev.close = lambda: None
        with self.assertRaises(CloseError):
            self.read()
        self.assertTrue(all(r["vehicle_id"] is None for r in self.sessions()))
        self.assertNotIn("private", self.sessions()[1]["details"])
