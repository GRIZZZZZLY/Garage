"""Проверки клиента на отдельном канале в памяти, без виртуального ЭБУ."""

import unittest

from garage.elm import Chunk, ElmClient, ElmError

INIT = [b"ATZ\r", b"ATE0\r", b"ATL0\r", b"ATS1\r", b"ATH0\r", b"ATSP0\r"]


class SpyLink:
    """Регистрирует каждый вызов до формирования ответа, включая ошибочные."""

    def __init__(self):
        self.sent = []
        self.replies = {b"ATZ\r": [Chunk(b"ATZ\r\nELM327 Test\r\n>")]}

    def exchange(self, request):
        self.sent.append(request)
        return self.replies.get(request, [Chunk(b"OK\r>")])


class ElmClientTest(unittest.TestCase):
    def setUp(self):
        self.link = SpyLink()
        self.client = ElmClient(self.link)

    def test_initialization_and_cr(self):
        with self.assertRaises(ValueError):
            self.client.read("010C")
        self.assertEqual(self.link.sent, [])
        self.client.initialize()
        with self.assertRaises(ValueError):
            self.client.initialize()
        self.assertEqual(self.link.sent, INIT)

    def test_only_exact_read_commands_reach_link(self):
        self.client.initialize()
        for bad in (
            "04",
            "04\r",
            "ATZ",
            "ATE0",
            "AT SH 7E0",
            "010C\r04",
            "010C\n04",
            "03\x00",
            "010c",
            " 03",
            "03 ",
            "00",
            "22F190",
            "команда",
            "",
            None,
            b"03",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.client.read(bad)
        self.assertEqual(self.link.sent, INIT)
        self.link.replies[b"03\r"] = [Chunk(b"43 00\r>")]
        self.assertEqual(self.client.read("03").value, ())
        self.assertEqual(self.link.sent, INIT + [b"03\r"])

    def test_fragmented_echo_crlf_and_prompt(self):
        self.client.initialize()
        data = b"\r\n010C\r\n41 0C 17 70\r\n\r\n>"
        self.link.replies[b"010C\r"] = [Chunk(bytes([b])) for b in data]
        row = self.client.read("010C")
        self.assertEqual((row.raw, row.value), ("41 0C 17 70", 1500))
        self.assertEqual(len(self.client.trace[-1].chunks), len(data))

    def test_deadline_is_for_whole_reply(self):
        self.client.initialize()
        self.link.replies[b"03\r"] = [Chunk(b"43 00\r", 300), Chunk(b">", 201)]
        with self.assertRaises(ElmError) as error:
            self.client.read("03")
        self.assertEqual(error.exception.status, "timeout")
        self.assertEqual(self.client.trace[-1].elapsed_ms, 500)
        self.assertEqual(self.client.trace[-1].chunks, (Chunk(b"43 00\r", 300),))

    def test_bad_initialization_blocks_polling(self):
        for command, response in ((b"ATZ\r", b"OK\r>"), (b"ATL0\r", b"?\r>")):
            with self.subTest(command=command):
                link = SpyLink()
                link.replies[command] = [Chunk(response)]
                client = ElmClient(link)
                with self.assertRaises(ElmError) as error:
                    client.initialize()
                self.assertEqual(error.exception.status, "initialization")
                with self.assertRaises(ValueError):
                    client.read("03")
                self.assertEqual(link.sent, INIT[: INIT.index(command) + 1])

    def test_timeout_during_initialization(self):
        self.link.replies[b"ATE0\r"] = [Chunk(b"OK\r")]
        with self.assertRaises(ElmError) as error:
            self.client.initialize()
        self.assertEqual(error.exception.status, "timeout")
        self.assertEqual(self.link.sent, INIT[:2])

    def test_loss_stops_session_without_retries(self):
        for response, status in (
            ([], "timeout"),
            ([Chunk(b"41 0C 17 70\r")], "timeout"),
            ([Chunk(b"UNABLE TO "), Chunk(b"CONNECT\r>")], "unable"),
            ([Chunk(b"010C\r>")], "protocol"),
            ([Chunk(b"\r>")], "protocol"),
            ([Chunk(b"41 0C 17 70\r>04\r>")], "protocol"),
            ([Chunk(b"41 0C 17 70\r41 0C 00 00\r>")], "protocol"),
            ([Chunk(b"\xff\r>")], "protocol"),
            ([Chunk(b"A" * 2049)], "protocol"),
        ):
            with self.subTest(status=status):
                link = SpyLink()
                link.replies[b"010C\r"] = response
                client = ElmClient(link)
                client.initialize()
                with self.assertRaises(ElmError) as error:
                    client.read("010C")
                self.assertEqual(error.exception.status, status)
                with self.assertRaises(ValueError):
                    client.read("0105")
                with self.assertRaises(ValueError):
                    client.initialize()
                self.assertEqual(link.sent, INIT + [b"010C\r"])

    def test_interrupted_stream_does_not_yield_a_reading(self):
        def interrupted():
            yield Chunk(b"41 0C 17 70\r")
            raise OSError("обрыв")

        self.link.replies[b"010C\r"] = interrupted()
        self.client.initialize()
        with self.assertRaises(ElmError) as error:
            self.client.read("010C")
        self.assertEqual(error.exception.status, "disconnected")
        with self.assertRaises(ValueError):
            self.client.read("010D")
        self.assertEqual(self.link.sent, INIT + [b"010C\r"])

    def test_no_data_and_broken_are_not_loss_of_connection(self):
        self.client.initialize()
        self.link.replies.update(
            {
                b"03\r": [Chunk(b"NO DATA\r>")],
                b"07\r": [Chunk(b"47 01 03\r>")],
                b"0A\r": [Chunk(b"4A 00\r>")],
            }
        )
        rows = [self.client.read(q) for q in ("03", "07", "0A")]
        self.assertEqual(
            [(r.status, r.value) for r in rows],
            [("nodata", None), ("broken", None), ("ok", ())],
        )
