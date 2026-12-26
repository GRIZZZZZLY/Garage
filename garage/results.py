"""Результаты уже состоявшегося чтения. Не открывает канал связи."""

from dataclasses import dataclass

from .obd import CODES, FREEZE_MAP, FROZEN, LIVE, REQUESTS, TRIGGER, UNITS
from .usb_report import decode

GROUPS = {"03": "Сохранён", "07": "Ожидает подтверждения", "0A": "Постоянный"}
# Краткие авторские пояснения. Границы применимости и источники в SOURCES.md.
MEANINGS = {
    "P0301": "Пропуски воспламенения в цилиндре 1",
    "P0133": "Медленный отклик датчика кислорода",
}
STATES = {
    "empty": "Кодов нет",
    "missing": "Нет ответа блока",
    "nodata": "Нет данных (NO DATA)",
    "no_frame": "Кадр не сохранён",
    "unsupported": "Не поддерживается",
    "skipped": "Не проверено",
    "cancelled": "Чтение отменено",
    "timeout": "Тайм-аут",
    "broken": "Повреждён ответ",
    "unable": "Нет связи",
    "adapter": "Команда не распознана адаптером",
    "error": "Ошибка обмена",
    "closing": "Закрытие не подтверждено",
    "partial": "Частичный результат",
    "ok": "Чтение завершено",
}


def number(n):
    return f"{n:,}".removesuffix(".0").replace(",", " ").replace(".", ",")


@dataclass(frozen=True)
class Field:
    status: str
    value: object = None
    unit: str = ""
    raw: tuple[str, ...] = ()
    nrc: str = ""

    @property
    def text(self):
        if self.status == "rejected":
            return f"Блок отклонил запрос ({self.nrc})"
        if self.status != "ok":
            return STATES[self.status]
        if self.unit:
            return f"{number(self.value)} {self.unit}"
        if isinstance(self.value, tuple):
            return ", ".join(self.value)
        return str(self.value)


@dataclass(frozen=True)
class Issue:
    code: str
    request: str
    address: str
    freeze: str = ""

    @property
    def group(self):
        return GROUPS[self.request]

    @property
    def title(self):
        return MEANINGS.get(self.code, "Нет проверенной расшифровки")

    @property
    def status(self):
        return " · ".join(
            filter(None, (self.group, "Стоп-кадр" if self.freeze else "", self.address))
        )


@dataclass(frozen=True)
class Block:
    address: str
    fields: dict[str, Field]

    def get(self, q):
        return self.fields.get(q, Field("skipped"))

    @property
    def cause(self):
        result = self.get(TRIGGER)
        return (
            result
            if result.status != "skipped" or self.get(FREEZE_MAP).status == "ok"
            else self.get(FREEZE_MAP)
        )

    @property
    def issues(self):
        return tuple(
            Issue(
                code,
                q,
                self.address,
                " · ".join(self.get(key).text for key in FROZEN)
                if q == "03" and self.cause.value == code
                else "",
            )
            for q in CODES
            for code in self.get(q).value or ()
        )


@dataclass(frozen=True)
class Result:
    profile: str | None
    source: str
    protocol: str
    status: str
    blocks: tuple[Block, ...]
    failure: str = ""

    @property
    def issues(self):
        return tuple(issue for block in self.blocks for issue in block.issues)

    @property
    def clean(self):
        return (
            self.status == "ok"
            and bool(self.blocks)
            and all(
                block.get(q).status == "empty" for block in self.blocks for q in CODES
            )
        )

    def at(self, address):
        return next(b for b in self.blocks if b.address == address)


def from_document(doc):
    """Пересчитать ответы из исходных строк, включая маски каждого адреса."""
    shot = decode(doc)
    stop = shot.next_request()
    failure = doc.get("failure", "")
    if failure == "unsupported":
        failure = "adapter"
    blocks = []
    for page in shot.pages:
        a = page.address
        fields = {
            "0100": Field(
                "ok", tuple(f"{pid:02X}" for pid in page.pids), raw=(page.raw,)
            )
        }
        for q in REQUESTS:
            fields[q] = Field("skipped")
            item = shot.results.get(q, {}).get(a)
            if item:
                value = item.get("value")
                fields[q] = Field(
                    item["status"],
                    tuple(value) if q in CODES and value is not None else value,
                    item.get("unit", ""),
                    tuple(item["raw"]),
                    item.get("nrc", ""),
                )
            elif a not in shot.expected(q):
                # Отсутствие карты или причины не говорит о поддержке полей кадра.
                if (
                    q in LIVE
                    or (q == TRIGGER and fields[FREEZE_MAP].status == "ok")
                    or (q in FROZEN and fields[TRIGGER].status == "ok")
                ):
                    fields[q] = Field("unsupported")
            elif stop == q:
                fields[q] = Field(failure or "cancelled")
        blocks.append(Block(a, fields))
    return Result(
        doc["profile"],
        doc["source"],
        doc["protocol"],
        doc["status"],
        tuple(blocks),
        failure,
    )


def from_trip(trip, seconds):
    """В записях 0.1 вместо адреса задана метка симулятора."""
    record = trip.record
    fields = {}
    for r in record.at(seconds).readings:
        status = (
            "empty" if r.status == "ok" and r.q in CODES and not r.value else r.status
        )
        fields[r.q] = Field(
            status, r.value, UNITS.get(LIVE.get(r.q), ""), (r.raw,) if r.raw else ()
        )
    frame = trip.freeze
    if frame and frame["code"] in (fields["03"].value or ()):
        fields[TRIGGER] = Field("ok", frame["code"])
        for q, key in zip(FROZEN, ("rpm", "coolant_c", "speed_kmh"), strict=True):
            fields[q] = Field("ok", frame[key], UNITS[FROZEN[q]])
    complete = all(f.status in ("ok", "empty") for f in fields.values())
    return Result(
        record.profile,
        record.source,
        "simulator",
        "ok" if complete else "partial",
        (Block(record.ecu, fields),),
    )
