"""Разбор ответов симулятора 0.1. Формат кодов относится только к этой модели."""

import re
from dataclasses import dataclass

REQUESTS = ("010C", "0105", "010D", "03", "07", "0A")
_BYTE_STRING = re.compile(r"[0-9A-F]{2}(?: [0-9A-F]{2})+")


@dataclass(frozen=True)
class Reading:
    q: str
    raw: str | None
    status: str
    value: int | float | tuple[str, ...] | None = None


def _code(high: int, low: int) -> str:
    family = "PCBU"[high >> 6]
    return f"{family}{(high >> 4) & 3}{high & 15:X}{low:02X}"


def decode(q: str, raw: str | None, *, null_status: str | None = None) -> Reading:
    """Для двух разных причин отсутствия ответа экспорт содержит один и тот же null."""
    if q not in REQUESTS:
        raise ValueError(f"неизвестный запрос {q!r}")
    if raw is None:
        if null_status not in ("timeout", "unsupported"):
            raise ValueError("при raw=null нужен статус timeout или unsupported")
        return Reading(q, None, null_status)
    if not isinstance(raw, str):
        raise ValueError("поле raw должно содержать строку или null")
    if raw == "NO DATA":
        return Reading(q, raw, "nodata")

    broken = Reading(q, raw, "broken")
    if not _BYTE_STRING.fullmatch(raw):
        return broken
    data = bytes.fromhex(raw)
    if data[0] != int(q[:2], 16) + 0x40:
        return broken

    if q.startswith("01"):
        size = 4 if q == "010C" else 3
        if len(data) != size or data[1] != int(q[2:], 16):
            return broken
        if q == "010C":
            value = (256 * data[2] + data[3]) / 4
        elif q == "0105":
            value = data[2] - 40
        else:
            value = data[2]
        return Reading(q, raw, "ok", value)

    # После режима в учебной записи идёт количество двухбайтовых кодов.
    if len(data) != 2 + 2 * data[1]:
        return broken
    codes = tuple(_code(data[i], data[i + 1]) for i in range(2, len(data), 2))
    return Reading(q, raw, "ok", codes)
