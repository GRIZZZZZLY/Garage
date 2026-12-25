"""Карты режима 01. Ответы — синтетические байты без доступа к устройствам."""

import unittest

from garage.pids import lines, parse_pages, protocol_code
from garage.usb import UsbError


class MapsTest(unittest.TestCase):
    def test_all_bits_and_ranges(self):
        for base in range(0, 256, 32):
            for bit in range(32):
                mask = 1 << (31 - bit)
                raw = f"41{base:02X}{mask:08X}"
                if base == 224 and bit == 31:
                    with self.assertRaises(UsbError):
                        parse_pages(base, [raw])
                    continue
                (page,) = parse_pages(base, [raw])
                self.assertEqual(page.pids, () if bit == 31 else (base + bit + 1,))
                self.assertEqual(page.more, bit == 31)
                self.assertIsNone(page.address)

    def test_known_mask_and_empty_set(self):
        (found,) = parse_pages(0, ["41 00 08 18 00 01"])
        self.assertEqual(found.pids, (5, 12, 13))
        self.assertTrue(found.more)
        (zero,) = parse_pages(0, ["41 00 00 00 00 00"])
        self.assertEqual(zero.pids, ())
        self.assertFalse(zero.more)

    def test_can_11_and_29_bit_with_fill_byte(self):
        for line, address in (
            ("7E8 06 41 00 08 18 00 00 00", "7E8"),
            ("7E906410008180000", "7E9"),
            ("18 DA F1 10 06 41 00 08 18 00 00 AA", "18DAF110"),
            ("18DAF111 06 41 00 08 18 00 00", "18DAF111"),
        ):
            with self.subTest(line=line):
                (page,) = parse_pages(0, [line])
                self.assertEqual((page.pids, page.address), ((5, 12, 13), address))

    def test_k_line_header_and_checksum(self):
        for header, protocols in (("48 6B 10", "3"), ("86 F1 10", "45")):
            message = header + " 41 00 00 10 00 00"
            check = sum(bytes.fromhex(message)) & 255
            (page,) = parse_pages(0, [f"{message} {check:02X}"])
            self.assertEqual(
                (page.protocols, page.address, page.pids), (protocols, "10", (12,))
            )
            with self.assertRaises(UsbError):
                parse_pages(0, [f"{message} {check ^ 1:02X}"])

    def test_echo_search_and_initialization(self):
        raw = b"01 00\r\nSEARCHING...\rBUS INIT: ...OK\r7e8 06 41 00 00 10 00 00\r>"
        self.assertEqual(lines("0100", raw), ["7E8 06 41 00 00 10 00 00"])
        self.assertEqual(
            lines("0100", b"SEARCHING...410000100000\r>"), ["410000100000"]
        )

    def test_reject_ambiguous_frames(self):
        payload = "41 00 00 10 00 00"
        for frames in (
            [payload, payload],
            [payload, "7E8 06 " + payload],
            ["7E8 06 " + payload] * 2,
            ["7E8 06 " + payload, "18DAF110 06 " + payload],
        ):
            with self.subTest(frames=frames), self.assertRaises(UsbError):
                parse_pages(0, frames)

    def test_reject_unexpected_messages(self):
        for raw in (
            b"NO DATA\r>",
            b"UNABLE TO CONNECT\r>",
            b"STOPPED\r>",
            b"CAN ERROR\r>",
            b"?\r>",
            b"0100\r>",
            b"SEARCHING...\r>",
            b"410000100000\r",
            b"410000100000\r>04\r>",
            b"4100\x0000100000\r>",
        ):
            with self.subTest(raw=raw), self.assertRaises(UsbError):
                lines("0100", raw)
        for frame in (
            "41 00",
            "41 20 08 18 00 00",
            "7E8 07 41 00 00 10 00 00",
            "41 00 GG 18 00 00",
            "7E0 06 41 00 00 10 00 00",
            "41 00 08 18 00 00 00",
            "7F 01 11",
            "43 00 08 18 00 00",
        ):
            with self.subTest(frame=frame), self.assertRaises(UsbError):
                parse_pages(0, [frame])

    def test_protocol_is_not_guessed(self):
        for reply in ("6", "A6"):
            self.assertEqual(protocol_code([reply]), "6")
        for reply in ([], ["0"], ["A0"], ["A"], ["?", "A6"], ["AUTO"], ["AA"]):
            with self.assertRaises(UsbError):
                protocol_code(reply)
