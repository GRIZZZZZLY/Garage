"""Контроль на границе канала. Реальных устройств здесь нет."""

import unittest
from dataclasses import replace
from unittest.mock import patch

from garage.elm import Chunk, ElmClient, ElmError
from garage.library import ROOT
from garage.source import load_recording
from garage.virtual_elm import simulate

# Сверяем байты с независимым эталоном, не заимствуем список из клиента.
INIT = [b"ATZ\r", b"ATE0\r", b"ATL0\r", b"ATS1\r", b"ATH0\r", b"ATSP0\r"]
READS = [b"010C\r", b"0105\r", b"010D\r", b"03\r", b"07\r", b"0A\r"]


class Recorder:
    def __init__(self):
        self.sent = []

    def exchange(self, request):
        self.sent.append(request)
        if request == b"ATZ\r":
            return [Chunk(b"ELM327 Test\r>")]
        if request in INIT:
            return [Chunk(b"OK\r>")]
        return [Chunk(b"NO DATA\r>")]


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.link = Recorder()

    def test_idle_until_initialize_and_finite_plan(self):
        client = ElmClient(self.link, steps=2)
        with self.assertRaises(ValueError):
            client.read("010C")
        self.assertEqual(self.link.sent, [])
        client.initialize()
        for request in READS * 2:
            self.assertEqual(client.read(request[:-1].decode()).status, "nodata")
        with self.assertRaises(ValueError):
            client.read("010C")
        with self.assertRaises(ValueError):
            client.initialize()
        self.assertEqual(self.link.sent, INIT + READS * 2)

    def test_unplanned_stops_before_transmission(self):
        for bad in (
            "0105",
            "03",
            "0A",
            "0100",
            "04",
            "08",
            "ATZ",
            "ATSP0",
            "22F190",
            "010C\r04",
            "010C\n",
            "010C\x00",
            " 010C",
            "010c",
            "010С",
            b"010C",
            None,
        ):
            with self.subTest(bad=bad):
                link = Recorder()
                client = ElmClient(link, steps=1)
                client.initialize()
                with self.assertRaises(ValueError):
                    client.read(bad)
                with self.assertRaises(ValueError):
                    client.read("010C")
                self.assertEqual(link.sent, INIT)

    def test_repeated_or_skipped_request_ends_plan(self):
        for wrong in ("010C", "010D"):
            with self.subTest(wrong=wrong):
                link = Recorder()
                client = ElmClient(link, steps=2)
                client.initialize()
                client.read("010C")
                with self.assertRaises(ValueError):
                    client.read(wrong)
                with self.assertRaises(ValueError):
                    client.read("0105")
                self.assertEqual(link.sent, INIT + READS[:1])

    def test_no_retry_after_failure(self):
        for fault in (OSError, RuntimeError):
            with self.subTest(fault=fault):
                client = ElmClient(self.link, steps=1)
                client.initialize()
                with patch.object(self.link, "exchange", side_effect=fault) as send:
                    with self.assertRaises(
                        ElmError if fault is OSError else RuntimeError
                    ):
                        client.read("010C")
                    for command in ("010C", "0105"):
                        with self.assertRaises(ValueError):
                            client.read(command)
                    send.assert_called_once_with(READS[0])

    def test_reentrant_read_blocked_until_reply(self):
        client = ElmClient(self.link, steps=1)
        client.initialize()

        def responding(request):
            with self.assertRaises(ValueError):
                client.read("0105")
            return [Chunk(b"41 0C 17 70\r>")]

        with patch.object(self.link, "exchange", side_effect=responding) as send:
            self.assertEqual(client.read("010C").value, 1500)
            send.assert_called_once_with(READS[0])
        client.read("0105")
        self.assertEqual(self.link.sent, INIT + READS[1:2])

    def test_wrong_source_and_invalid_second_frame_prevent_initialization(self):
        rec = load_recording(ROOT / "examples/logan-ok.json")
        frame = rec.at(310)
        bad = replace(
            frame, readings=(*frame.readings[:-1], replace(frame.readings[-1], q="04"))
        )
        changed = replace(rec, frames=(*rec.frames[:31], bad, *rec.frames[32:]))
        with patch("garage.virtual_elm.VirtualELM327") as adapter:
            for recording in (
                changed,
                replace(rec, source="usb"),
                replace(rec, ecu="other"),
                replace(rec, profile="unknown"),
            ):
                with (
                    self.subTest(source=recording.source),
                    self.assertRaises(ValueError),
                ):
                    simulate(recording, 300, steps=2)
            for steps in (True, 1.5, 0, -1, 62):
                with self.subTest(steps=steps), self.assertRaises(ValueError):
                    simulate(rec, 0, steps=steps)
            adapter.assert_not_called()

    def test_application_uses_scheduled_client(self):
        rec = load_recording(ROOT / "examples/kalina-ok.json")
        with patch("garage.virtual_elm.ElmClient", wraps=ElmClient) as constructor:
            session = simulate(rec, 100, steps=2)
        self.assertEqual(constructor.call_args.kwargs, {"steps": 2})
        self.assertEqual([x.request for x in session.trace], INIT + READS * 2)
