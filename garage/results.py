"""Результаты уже состоявшегося чтения. Не открывает канал связи."""

from dataclasses import dataclass, field

from .obd import CODES, FREEZE_MAP, FROZEN, LIVE, REQUESTS, TRIGGER, UNITS
from .usb_report import decode

from .codes import catalog, saved_text

GROUPS = {"03": "Сохранён", "07": "Ожидает подтверждения", "0A": "Постоянный"}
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
    saved: str = ""

    @property
    def group(self):
        return GROUPS[self.request]

    @property
    def definition(self):
        return catalog().resolve(self.code)

    @property
    def title(self):
        return self.definition.title

    @property
    def reference(self):
        return self.definition.reference

    @property
    def provenance(self):
        if not self.saved:
            return "При чтении пояснение не сохранено."
        if self.saved == self.definition.summary:
            return "Пояснение совпадает с сохранённым при чтении."
        return "При чтении · " + self.saved

    @property
    def status(self):
        return " · ".join(
            filter(None, (self.group, "Стоп-кадр" if self.freeze else "", self.address))
        )


@dataclass(frozen=True)
class Block:
    address: str
    fields: dict[str, Field]
    explanations: dict = field(default_factory=dict, compare=False, repr=False)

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
                saved_text(self.explanations, q, code),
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

    def absent(self, code):
        groups = [b.get(q).status for b in self.blocks for q in CODES]
        if not any(s in ("ok", "empty") for s in groups):
            return f"{code} · группы кодов не прочитаны."
        if self.status != "ok" or any(s not in ("ok", "empty") for s in groups):
            return f"{code} не получен в прочитанных группах. Проверка неполная."
        return f"{code} в полученных ответах не найден."

    def at(self, address):
        return next(b for b in self.blocks if b.address == address)


def _checks(shot, protocol, reply):
    from . import series, readiness
    from .usb import UsbError
    from .obd import _frame

    fields = {}
    addresses = {p.address for p in shot.pages if 1 in p.pids and p.address}
    for page in shot.pages:
        fields[page.address] = Field(
            "skipped" if page.address in addresses else "unsupported"
        )
    if not addresses or not reply:
        return fields
    try:
        if not isinstance(reply, list) or len(reply) > 32:
            raise ValueError
        values = series.decode(1, protocol, reply, addresses)
        for address, word in values.items():
            if word is None:
                fields[address] = Field("missing")
            else:
                raw = tuple(
                    line for line in reply if _frame(line, protocol)[0] == address
                )
                fields[address] = Field("ok", readiness.decode(word), raw=raw)
    except (UsbError, TypeError, ValueError):
        fields.update({a: Field("broken") for a in addresses})
    return fields


def from_document(doc, *, explanations=None, self_tests=None):
    """Пересчитать ответы из исходных строк, включая маски каждого адреса."""
    shot = decode(doc)
    stop = shot.next_request()
    failure = doc.get("failure", "")
    if failure == "unsupported":
        failure = "adapter"
    blocks = []
    checks = (
        _checks(shot, doc["protocol"], self_tests) if self_tests is not None else {}
    )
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
        if a in checks:
            fields["0101"] = checks[a]
        saved = explanations.get(a, {}) if isinstance(explanations, dict) else {}
        blocks.append(Block(a, fields, saved))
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
