"""Полный путь от учебного файла через виртуальный ELM327 до терминала."""

import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path

from garage.elm_display import render_session
from garage.source import load_recording
from garage.virtual_elm import VirtualELM327, simulate

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
READS = [b"010C\r", b"0105\r", b"010D\r", b"03\r", b"07\r", b"0A\r"]


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "garage", "elm327", *args],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
    )


class VirtualAdapterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.logan = load_recording(EXAMPLES / "logan-ok.json")

    def test_exact_bytes_and_echo_state(self):
        adapter = VirtualELM327(chunk_size=1)
        adapter.frame = self.logan.at()

        def reply(request):
            return b"".join(chunk.data for chunk in adapter.exchange(request))

        self.assertEqual(reply(b"ATZ\r"), b"ATZ\r\nELM327 Garage\r\n>")
        self.assertEqual(reply(b"ATE0\r"), b"ATE0\r\nOK\r\n>")
        self.assertEqual(reply(b"ATL0\r"), b"OK\r>")
        self.assertEqual(reply(b"010C\r"), b"41 0C 17 70\r>")
        self.assertTrue(reply(b"ATZ\r").startswith(b"ATZ\r\n"))
        for bad in (b"010C", b"03\n", b"04\r", b"03\r04\r", b"03\r\n"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                reply(bad)

    def test_all_recordings_until_first_loss(self):
        completed = 0
        stopped = 0
        for path in sorted(EXAMPLES.glob("*.json")):
            with self.subTest(path=path):
                rec = load_recording(path)
                session = simulate(rec, 0, steps=61, chunk_size=3)
                self.assertIs(session.recording, rec)
                expected_count = 30 if rec.scenario == "timeout" else 61
                requests = [item.request for item in session.trace[6:]]
                if rec.scenario == "timeout":
                    stopped += 1
                    self.assertEqual(session.error.status, "timeout")
                    self.assertEqual(session.frames[-1].seconds, 300)
                    self.assertEqual(session.frames[-1].readings, ())
                    self.assertEqual(requests.pop(), b"010C\r")
                else:
                    self.assertIsNone(session.error)
                self.assertEqual(requests, READS * expected_count)
                self.assertEqual(
                    len(session.frames), expected_count + int(session.error is not None)
                )
                for i in range(expected_count):
                    frame = session.frames[i]
                    self.assertEqual(frame.seconds, rec.frames[i].seconds)
                    self.assertEqual(
                        [(x.q, x.status, x.value) for x in frame.readings],
                        [(x.q, x.status, x.value) for x in rec.frames[i].readings],
                    )
                    completed += 1
        self.assertEqual((completed, stopped), (792, 2))

    def test_uses_bytes_and_not_ready_made_values(self):
        frame = self.logan.at(0)
        rpm = replace(frame.readings[0], raw="41 0C 17 71", value=9999)
        changed = replace(frame, readings=(rpm, *frame.readings[1:]))
        rec = replace(self.logan, frames=(changed, *self.logan.frames[1:]))
        result = simulate(rec, 0, chunk_size=1)
        self.assertEqual(result.frames[0].readings[0].value, 1500.25)

    def test_boundaries_and_selected_s(self):
        self.assertEqual(simulate(self.logan).frames[0].seconds, 300)
        self.assertEqual(simulate(self.logan, 600).frames[0].seconds, 600)
        for kwargs in (
            {"steps": 0},
            {"seconds": 600, "steps": 2},
            {"seconds": 1},
            {"chunk_size": 0},
            {"chunk_size": 2049},
            {"delay_ms": -1},
            {"fault": "04"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                simulate(self.logan, **kwargs)

    def test_no_prompt_unable_and_slow_response(self):
        on_time = simulate(self.logan, delay_ms=500, chunk_size=1)
        self.assertIsNone(on_time.error)
        self.assertEqual(on_time.trace[-1].elapsed_ms, 500)
        for options, status in (
            ({"fault": "unable"}, "unable"),
            ({"fault": "no-prompt"}, "timeout"),
            ({"delay_ms": 501}, "timeout"),
        ):
            with self.subTest(options=options):
                session = simulate(self.logan, steps=2, **options)
                self.assertEqual(session.error.status, status)
                self.assertEqual(len(session.frames), 1)
                self.assertFalse(session.frames[0].readings)
                self.assertEqual([x.request for x in session.trace[6:]], READS[:1])
                text = render_session(session)
                self.assertIn("Опрос остановлен", text)
                self.assertNotIn("1500 об/мин", text)
                self.assertNotIn("Кодов нет", text)

    def test_mid_frame_failure_keeps_only_completed_requests(self):
        frame = self.logan.frames[0]
        rows = list(frame.readings)
        rows[2] = replace(rows[2], raw=None, value=None, status="timeout")
        changed = replace(frame, readings=tuple(rows))
        rec = replace(self.logan, frames=(changed, *self.logan.frames[1:]))
        session = simulate(rec, 0, steps=2)
        self.assertEqual(session.error.command, "010D")
        self.assertEqual(session.frames[0].readings, frame.readings[:2])
        self.assertEqual([i.request for i in session.trace[6:]], READS[:3])

    def test_export_cannot_inject_commands_or_prompt(self):
        frame = self.logan.frames[0]
        row = replace(
            frame.readings[0], raw="41 0C 17 70\r>04\r", status="broken", value=None
        )
        altered = replace(frame, readings=(row, *frame.readings[1:]))
        rec = replace(self.logan, frames=(altered, *self.logan.frames[1:]))
        session = simulate(rec, 0)
        self.assertEqual(session.error.status, "protocol")
        self.assertEqual([i.request for i in session.trace[6:]], READS[:1])
        self.assertEqual(session.frames[0].readings, ())

    def test_cli_trace_and_profile(self):
        proc = run_cli("examples/kalina-pending.json", "--at", "300", "--trace")
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        for value in (
            "Учебные данные",
            "Виртуальный ELM327",
            "Lada Kalina",
            "simulator",
            "test-engine",
            "1500 об/мин",
            "P0301",
            r"ATZ\r",
            r"010C\r",
            ">",
        ):
            self.assertIn(value, proc.stdout)

    def test_cli_stops_at_loss_and_does_not_repeat_values(self):
        proc = run_cli("examples/logan-timeout.json", "--at", "290", "--steps", "3")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout.count("1578 об/мин"), 1)
        self.assertNotIn("310 с", proc.stdout)
        self.assertNotIn("Журнал обмена", proc.stdout)
        self.assertIn("Опрос остановлен", proc.stdout)
        self.assertIn("500 мс", proc.stdout)

    def test_no_free_command_or_port_argument(self):
        for option in ("--command", "--port"):
            with self.subTest(option=option):
                proc = run_cli("examples/logan-ok.json", option, "04")
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, "")
        proc = run_cli("config-examples/logan-initial.json")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("конфигурация", proc.stderr)
        self.assertEqual(proc.stdout, "")
