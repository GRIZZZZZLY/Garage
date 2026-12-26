"""Расширенные учебные примеры. Эти величины не входят в обмен с USB."""

from dataclasses import replace
from functools import lru_cache

from garage.json_file import read_json
from garage.obd import LIVE
from garage.paths import ROOT
from garage.results import Block, Field, from_document

EXTRA = {"0142": "В", "0106": "%", "0107": "%", "0104": "%", "010F": "°C"}
PARAMETERS = (*LIVE, *EXTRA)


def _kwp(payload):
    data = bytes.fromhex(payload)
    packet = bytes((0x80 + len(data), 0xF1, 0x10)) + data
    return (packet + bytes([sum(packet) & 255])).hex(" ").upper()


def _kalina(doc):
    payloads = {
        "010C": "41 0C 0D 00",
        "0105": "41 05 81",
        "010D": "41 0D 00",
        "03": "43 00 00 00 00 00 00",
        "07": "47 00 00 00 00 00 00",
        "0A": "4A 00 00 00 00 00 00",
        "020000": "42 00 00 40 00 00 00",
        "020200": "42 02 00 00 00",
    }
    doc.update(
        protocol="5",
        support=[_kwp("41 00 08 18 00 00")],
        responses=[
            {"request": q, "reply": [_kwp(data)]} for q, data in payloads.items()
        ],
    )


def build(kind):
    kalina = kind == "ok"
    path = "obd-kalina.json" if kalina else "obd-sample.json"
    doc = read_json(ROOT / "qa" / path, max_bytes=131072)
    if doc["source"] != "fixture" or doc["profile"] != (
        "kalina" if kalina else "logan"
    ):
        raise ValueError("Ожидался учебный пример выбранной машины")
    extra = (14.2, 3.1, 1.6, 28, 34)
    if kalina:
        _kalina(doc)
        extra = (13.8, 1.6, None, 20, 28)
    elif kind == "partial":
        doc.update(status="error", failure="timeout", responses=doc["responses"][:4])
        extra = (14.2,)
    elif kind in ("repair", "prior", "clean"):
        doc["responses"] = doc["responses"][:8]
        replies = {
            "010C": "04 41 0C 0C A8",
            "0105": "03 41 05 80",
            "03": "02 43 00",
            "07": "02 47 00",
            "020200": "05 42 02 00 00 00",
        }
        for row in doc["responses"]:
            if row["request"] in replies:
                row["reply"] = [s[:4] + replies[row["request"]] for s in row["reply"]]
        if kind == "prior":
            rows = {r["request"]: r for r in doc["responses"]}
            rows["010C"]["reply"] = ["7E8 04 41 0C 18 A8"]
            rows["0105"]["reply"] = ["7E8 03 41 05 73"]
            rows["010D"]["reply"] = ["7E8 03 41 0D 2F", "7E9 03 41 0D 2F"]
            rows["07"]["reply"] = ["7E8 04 47 01 03 01", "7E9 02 47 00"]
            extra = (14.1, 2.3, 1.6, 26, 32)
        elif kind == "clean":
            doc["responses"][:3] = read_json(ROOT / "qa" / path, max_bytes=131072)[
                "responses"
            ][:3]
        else:
            extra = (14.2, 0.8, 1.6, 19, 30)
    return doc, extra


@lru_cache(maxsize=10)
def fixture(kind):
    doc, extra = build(kind)
    result = from_document(doc)
    first, *rest = result.blocks
    fields = first.fields.copy()
    for q, value in zip(EXTRA, extra):
        fields[q] = (
            Field("ok", value, EXTRA[q]) if value is not None else Field("nodata")
        )
    return replace(result, blocks=(Block(first.address, fields), *rest))


@lru_cache(maxsize=8)
def measurements(kind):
    block = fixture(kind).blocks[0]
    return tuple(block.get(q).value for q in PARAMETERS)
