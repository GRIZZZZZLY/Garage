"""Входные байты, длины и адреса. Все ответы придуманы для проверки."""

import unittest

from garage.obd import decode_blocks
from garage.usb import UsbError


def kline(body, proto="3", address=0x10):
    data = bytes.fromhex(body)
    prefix = b"\x48\x6b" if proto == "3" else bytes([0x80 + len(data), 0xF1])
    message = prefix + bytes([address]) + data
    return (message + bytes([sum(message) & 255])).hex(" ").upper()


def one(query, *frames, protocol="6", address="7E8"):
    return decode_blocks(query, frames, protocol, {address})[0]


class ObdTest(unittest.TestCase):
    def test_boundaries_and_quarter_rpm(self):
        for command, frame, value, unit in (
            ("010C", "7E8 04 41 0C FF FF 00 00 00", 16383.75, "об/мин"),
            ("010C", "7E804410C0001", 0.25, "об/мин"),
            ("0105", "7E8 03 41 05 00", -40, "°C"),
            ("010D", "7E8 03 41 0D FF", 255, "км/ч"),
            ("020C00", "7E8 05 42 0C 00 00 00", 0, "об/мин"),
        ):
            with self.subTest(command=command):
                b = one(command, frame)
                self.assertEqual((b["value"], b["unit"]), (value, unit))

    def test_extended_address_and_padding(self):
        for header in ("18 DA F1 10", "18DAF110"):
            block = one(
                "03",
                header + " 04 43 01 D1 23 FF FF FF",
                protocol="7",
                address="18DAF110",
            )
            self.assertEqual(block["value"], ["U1123"])

    def test_interleaved_isotp(self):
        frames = [
            "7E8 10 0A 43 04 03 01 52 34",
            "7E9 02 43 00",
            "7E8 21 AB CD FE DC 00 00 00",
        ]
        a, b = decode_blocks("03", frames, "8", {"7E8", "7E9"})
        self.assertEqual(a["value"], ["P0301", "C1234", "B2BCD", "U3EDC"])
        self.assertEqual(a["raw"], frames[::2])
        self.assertEqual((b["status"], b["value"]), ("empty", []))

    def test_reject_incomplete_duplicate_or_reordered_frames(self):
        first = "7E8 10 08 43 03 03 01 52 34"
        for frames in (
            (first,),
            (first, "7E8 22 01 30"),
            (first, "7E8 21 01"),
            (first, "7E8 21 01 30", "7E8 22 01 30"),
            ("7E8 02 43 00",) * 2,
            ("7E8 21 43 00",),
        ):
            with self.subTest(frames=frames), self.assertRaises(UsbError):
                one("03", *frames)

    def test_reject_wrong_mode_pid_count_or_frame(self):
        for command, frame in (
            ("03", "7E8 02 47 00"),
            ("03", "7E8 04 43 00 03 01"),
            ("03", "7E8 04 43 01 00 00"),
            ("03", "7E8 02 43 01"),
            ("03", "7E8 03 43 00 00"),
            ("03", "7E8 06 43 02 01 33 01 33"),
            ("010C", "7E8 03 41 0C 00"),
            ("0105", "7E8 03 41 0D 40"),
            ("020500", "7E8 04 42 05 01 40"),
            ("020500", "7E8 03 42 05 40"),
            ("020200", "7E8 04 42 02 00 03"),
            ("020000", "7E8 06 42 00 00 01 02 03"),
            ("010C", "7E8 02 41"),
            ("03", "7E9 02 43 00"),
            ("03", "43 00"),
            ("03", "7E8 03 7F 07 11"),
            ("03", "7E8 03 7F 03 78"),
            ("04", "7E8 01 44"),
            ("03", "7E8 02 43 0G"),
        ):
            with self.subTest(frame=frame), self.assertRaises(UsbError):
                one(command, frame)

    def test_negative_response_not_empty(self):
        result = one("0A", "7E8 03 7F 0A 11")
        self.assertEqual((result["status"], result["nrc"]), ("rejected", "11"))
        self.assertNotIn("value", result)

    def test_kline_without_count_byte(self):
        for protocol in "345":
            first = kline("43 03 01 01 33 04 20", protocol)
            second = kline("43 03 02 00 00 00 00", protocol)
            b = one("03", first, second, protocol=protocol, address="10")
            self.assertEqual(b["value"], ["P0301", "P0133", "P0420", "P0302"])
            b = one(
                "07",
                kline("47 00 00 00 00 00 00", protocol),
                protocol=protocol,
                address="10",
            )
            self.assertEqual(b["status"], "empty")

    def test_kline_bad_length_checksum_or_padding(self):
        correct = kline("41 05 74")
        for frame in (
            correct[:-2] + "FF",
            kline("41 05 74", "4"),
            kline("41 05 74", address=0x11),
        ):
            with self.assertRaises(UsbError):
                one("0105", frame, protocol="3", address="10")
        for body in ("43 00", "43 00 00 03 01 00 00", "43 01 03 01"):
            with self.assertRaises(UsbError):
                one("03", kline(body), protocol="3", address="10")

    def test_only_real_zero_trigger_means_no_frame(self):
        self.assertEqual(one("020200", "7E8 05 42 02 00 00 00")["status"], "no_frame")
        self.assertEqual(one("020200", "7E8 05 42 02 00 00 01")["value"], "P0001")
