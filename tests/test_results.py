"""Пересчёт по адресам без графической среды и транспорта."""

import json
import unittest

from garage.obd import CODES, LIVE, FROZEN
from garage.paths import ROOT
from garage.results import from_document, from_trip
from garage.usb import UsbError
from garage.library import Trip
from garage.source import parse_recording


class AddressTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(
            (ROOT / "qa" / "obd-sample.json").read_text(encoding="utf-8")
        )
        self.answers = {r["request"]: r for r in self.doc["responses"]}

    def test_originals_stay_identical_except_profile(self):
        kalina = json.loads(
            (ROOT / "qa" / "obd-kalina.json").read_text(encoding="utf-8")
        )
        self.assertEqual(self.doc | {"profile": "kalina"}, kalina)
        for doc in (self.doc, kalina):
            result = from_document(doc)
            self.assertEqual(
                (result.source, result.profile, result.protocol),
                ("fixture", doc["profile"], "6"),
            )
            a, b = result.blocks
            self.assertEqual((a.address, b.address), ("7E8", "7E9"))
            self.assertEqual([a.get(q).value for q in LIVE], [1500, 76, 0])
            self.assertEqual(
                [a.get(q).value for q in CODES], [("P0301",), ("P0133",), ()]
            )
            self.assertEqual(a.get("0A").status, "empty")
            self.assertEqual([a.get(q).value for q in FROZEN], [2000, 90, 45])
            self.assertEqual(a.cause.text, "P0301")
            self.assertEqual(
                [issue.freeze for issue in a.issues],
                ["2 000 об/мин · 90 °C · 45 км/ч", ""],
            )
            self.assertEqual(
                [b.get(q).status for q in LIVE], ["unsupported", "unsupported", "ok"]
            )
            self.assertEqual(b.get("010D").value, 0)
            self.assertEqual(b.cause.status, "no_frame")
            self.assertFalse(any(b.get(q).value is not None for q in FROZEN))
            self.assertTrue(all(b.get(q).status == "empty" for q in CODES))

    def test_repeated_code_never_borrows_a_frame(self):
        self.answers["03"]["reply"][1] = "7E9 04 43 01 03 01"
        self.answers["07"]["reply"][1] = "7E8 04 47 01 03 01"
        result = from_document(self.doc)
        self.assertEqual(
            [(a.code, a.address, a.request, bool(a.freeze)) for a in result.issues],
            [
                ("P0301", "7E8", "03", True),
                ("P0301", "7E8", "07", False),
                ("P0301", "7E9", "03", False),
            ],
        )
        self.assertEqual(result.at("7E9").get("03").raw, ("7E9 04 43 01 03 01",))

    def test_unknown_kept_and_orphan_frame_preserved(self):
        self.answers["03"]["reply"][0] = "7E8 04 43 01 13 37"
        a = from_document(self.doc).at("7E8")
        self.assertEqual(a.issues[0].code, "P1337")
        self.assertIn("Нет проверенной", a.issues[0].title)
        self.assertFalse(a.issues[0].freeze)
        self.assertEqual(a.cause.value, "P0301")

    def test_missing_nodata_rejected_and_partial_frame(self):
        self.doc["status"] = "partial"
        self.answers["010D"]["reply"].pop()
        self.answers["07"]["reply"] = ["NO DATA"]
        self.answers["0A"]["reply"][0] = "7E8 03 7F 0A 11"
        self.answers["020C00"]["reply"] = ["NO DATA"]
        result = from_document(self.doc)
        self.assertFalse(result.clean)
        a, b = result.blocks
        self.assertEqual(b.get("010D").status, "missing")
        self.assertEqual(a.get("010D").value, 0)
        self.assertEqual(a.get("07").status, "nodata")
        self.assertEqual((a.get("0A").status, a.get("0A").nrc), ("rejected", "11"))
        self.assertIn("NO DATA", a.issues[0].freeze)
        self.assertNotIn("1 500", a.issues[0].freeze)

    def test_interruption_stops_at_exact_request(self):
        self.doc["responses"] = self.doc["responses"][:4]
        for failure in ("timeout", "broken", "unsupported", "error", None):
            doc = self.doc | (
                {"status": "error", "failure": failure}
                if failure
                else {"status": "cancelled"}
            )
            result = from_document(doc)
            a, b = result.blocks
            self.assertFalse(result.clean)
            status = "adapter" if failure == "unsupported" else failure or "cancelled"
            for block in (a, b):
                self.assertEqual(block.get("07").status, status)
                self.assertEqual(block.get("0A").status, "skipped")
                self.assertEqual(block.cause.status, "skipped")
            self.assertFalse(a.issues[0].freeze)
            self.assertEqual(b.get("03").status, "empty")
        with self.assertRaises(UsbError):
            from_document(self.doc | {"status": "error", "failure": "untrusted"})

    def test_no_invented_state_if_mask_absent(self):
        self.doc["status"] = "partial"
        self.answers["020000"]["reply"] = ["NO DATA"]
        self.doc["responses"] = self.doc["responses"][:7]
        result = from_document(self.doc)
        self.assertEqual(result.at("7E8").cause.status, "nodata")
        self.assertFalse(result.issues[0].freeze)

    def test_all_legacy_frames_preserve_null_status_and_identity(self):
        files = list((ROOT / "examples").glob("*.json"))
        self.assertEqual(len(files), 14)
        seen = set()
        for path in files:
            recording = parse_recording(
                json.loads(path.read_text(encoding="utf-8")), path
            )
            trip = Trip(1, recording, None)
            for frame in recording.frames:
                result = from_trip(trip, frame.seconds)
                self.assertEqual(result.profile, recording.profile)
                block = result.at(recording.ecu)
                self.assertEqual(block.cause.status, "skipped")
                for item in frame.readings:
                    field = block.get(item.q)
                    self.assertEqual(item.value, field.value)
                    if item.status != "ok":
                        self.assertEqual(field.status, item.status)
                        self.assertFalse(result.clean)
                    seen.add(field.status)
        self.assertEqual(
            seen, {"ok", "empty", "unsupported", "nodata", "timeout", "broken"}
        )
