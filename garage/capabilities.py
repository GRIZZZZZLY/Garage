"""Сведения об автомобиле и функциях из уже проверенных ответов. Без транспорта."""

from dataclasses import dataclass
import json

from . import pids, series
from .results import Field
from .usb import UsbError

CATALOG = "3.3"
# Полное правило задаёт проверяемые позиции и только доказанные ими поля.
# Здесь только тестовые описания. Автономный паспорт ведёт garage.passport.
DESCRIPTIONS = ()


@dataclass(frozen=True)
class Description:
    rule: str
    positions: tuple[tuple[int, int], ...]
    fields: tuple[tuple[str, str], ...]


def resolve(vin, descriptions=DESCRIPTIONS):
    """Пересечение применимых описаний. Один префикс никогда не выбирает модель."""
    matches = [
        d
        for d in descriptions
        if d.positions
        and any(i >= 3 for i, _ in d.positions)
        and all(0 <= i < len(vin) and vin[i] == b for i, b in d.positions)
    ]
    rows = []
    for key in sorted({k for d in matches for k, _ in d.fields}):
        evidence = [(d.rule, v) for d in matches for k, v in d.fields if k == key]
        values = {v for _, v in evidence}
        known = len(values) == 1 and len(evidence) == len(matches)
        rows.append(
            dict(
                name=key,
                value=evidence[0][1] if known else None,
                status="Определено"
                if known
                else "Конфликт данных"
                if len(values) > 1
                else "Недостаточно данных",
                evidence=evidence,
                catalog=CATALOG,
            )
        )
    return tuple(rows)


def metadata(record):
    if record is not None:
        try:
            data = json.loads(record["details"])
            if isinstance(data, dict):
                return data
        except (ValueError, KeyError, TypeError, RecursionError, IndexError):
            pass
    return {}


@dataclass(frozen=True)
class Capability:
    address: str
    key: str
    title: str
    state: str
    value: str
    evidence: str
    action: str = "Сведения"


@dataclass(frozen=True)
class Definition:
    protocol: str
    address: str
    version: str
    key: str
    title: str
    source: str
    unit: str = ""


def described(protocol, address, version, definitions, observations):
    """Только уже проверенные значения. Описание не даёт прав на отправку запроса."""
    if not version:
        return ()
    rows = []
    for d in definitions:
        if (d.protocol, d.address, d.version) != (protocol, address, version):
            continue
        field = observations.get(d.key, Field("skipped"))
        state = "Требуется проверка" if field.status == "skipped" else field.text
        value = ""
        if field.status == "ok" and field.value is not None:
            state = "Прочитано"
            value = (
                ("Включено" if field.value else "Выключено")
                if isinstance(field.value, bool)
                else field.text
            )
        rows.append(
            Capability(
                address,
                d.key,
                d.title + (" · " + d.unit if d.unit else ""),
                state,
                value,
                d.source + " · " + d.version,
            )
        )
    return tuple(rows)


def parameter(address, pid, declared, field, rule):
    title = pids.KEY_PIDS.get(pid) or pids.OTHER_PIDS.get(pid) or ""
    unit = series.UNITS[series.PIDS.index(pid)] if pid in series.PIDS else ""
    if unit:
        title += " · " + unit
    if field.status == "ok":
        state = "Прочитано" if declared else "Конфликт данных"
        value = field.text
        if not declared:
            rule += " · не заявлено, но получен ответ"
    elif field.status not in ("unsupported", "skipped"):
        state, value = field.text, ""
    else:
        state = "Заявлено блоком" if declared else "Не заявлено этим блоком"
        value = ""
    if declared and pid not in series.PIDS:
        rule += " · нет проверенного декодера"
    return Capability(address, f"PID {pid:02X}", title, state, value, rule)


def capabilities(result=None, record=None):
    """Для карты и ряда заново разбираем маски. Никогда не берём значения из соседнего сеанса."""
    maps, values, more = {}, {}, set()
    if result:
        for b in result.blocks:
            field = b.get("0100")
            if field.status != "ok":
                continue
            maps[b.address, 0] = {int(v, 16) for v in field.value}
            if field.raw and pids.parse_pages(0, list(field.raw))[0].more:
                more.add((b.address, 32))
            for pid in series.PIDS:
                values[b.address, pid] = b.get(f"01{pid:02X}")
    elif record is not None:
        info = metadata(record)
        protocol = record["protocol"]
        if not protocol or info.get("kind") not in ("supported", "monitor"):
            return ()
        expected = set()
        base = 0
        try:
            for event in info["events"]:
                if event["status"] != "ok" or event["request"] != f"01{base:02X}":
                    continue
                pages = pids.parse_pages(base, [b["raw"] for b in event["blocks"]])
                if base and {p.address for p in pages} != expected:
                    raise ValueError
                expected = set()
                for p in pages:
                    if protocol not in p.protocols:
                        raise ValueError
                    addr = p.address or "Без адреса"
                    maps[addr, base] = set(p.pids)
                    if p.more:
                        more.add((addr, base + 32))
                        expected.add(p.address)
                base += 32
                if not expected:
                    break
            if info["kind"] == "monitor":
                doc = series.trace_document(
                    protocol, info["trace"], info.get("marks", [])
                )
                series.check_trace(doc)
                for sample in doc["points"]:
                    pid = sample["pid"]
                    for addr, value in sample["values"].items():
                        if value is not None:
                            values[addr, pid] = Field(
                                "ok",
                                series.state_text(pid, value)
                                if pid in series.STATES
                                else value,
                                series.UNITS[series.PIDS.index(pid)],
                            )
                        else:
                            values.setdefault((addr, pid), Field("missing"))
        except (UsbError, KeyError, ValueError, IndexError, TypeError, AttributeError):
            raise UsbError(
                "Не удалось проверить карты или ряд измерений этой записи."
            ) from None
    rows = []
    for (addr, base), ids in sorted(maps.items()):
        known = {pid for pid in series.PIDS if base < pid < base + 32}
        for pid in sorted(ids | known, key=lambda n: (n not in ids, n)):
            field = values.get((addr, pid), Field("skipped"))
            rows.append(
                parameter(
                    addr,
                    pid,
                    pid in ids,
                    field,
                    f"Карта 01{base:02X} · {base + 1:02X}–{base + 31:02X}",
                )
            )
        if (addr, base + 32) in more and (addr, base + 32) not in maps:
            rows.append(
                Capability(
                    addr,
                    f"01{base + 32:02X}",
                    "Следующая карта",
                    "Не проверено",
                    "",
                    "Блок заявил продолжение. Отдельное чтение списка параметров.",
                )
            )
    return tuple(rows)
