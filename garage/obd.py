"""Ответы реальных форматов OBD-II с заголовками, без доступа к устройствам."""

import re
from collections import defaultdict

from .decoder import _code
from .pids import KEY_PIDS
from .usb import UsbError

CODES = {"03": "Сохранённые", "07": "Ожидающие подтверждения", "0A": "Постоянные"}
UNITS = {0x0C: "об/мин", 0x05: "°C", 0x0D: "км/ч"}
LIVE = {f"01{pid:02X}": pid for pid in KEY_PIDS}
FROZEN = {f"02{pid:02X}00": pid for pid in KEY_PIDS}
FREEZE_MAP = "020000"
TRIGGER = "020200"
REQUESTS = (*LIVE, *CODES, FREEZE_MAP, TRIGGER, *FROZEN)


def _require(condition, message="Неверный формат ответа OBD-II."):
    if not condition:
        raise UsbError(message, status="broken")


def _frame(line, protocol):
    _require(isinstance(line, str) and 0 < len(line) <= 64)
    _require(re.fullmatch(r"[A-F0-9]+(?: +[A-F0-9]+)*", line))
    parts = line.split()
    data = "".join(parts)
    if protocol in ("6", "8"):
        size = 3
        _require(re.fullmatch(r"7E[89A-F]", data[:size]))
    elif protocol in ("7", "9"):
        size = 8
        _require(re.fullmatch(r"18DAF1[0-9A-F]{2}", data[:size]))
    else:
        _require(protocol in ("3", "4", "5"))
        size = 0
    if len(parts) > 1:
        _require(len(parts[0]) in ((2, 8) if size == 8 else (size or 2,)))
        _require(all(len(p) == 2 for p in parts[1:]))
    _require((len(data) - size) % 2 == 0)
    raw = bytes.fromhex(data[size:])
    if size:
        _require(2 <= len(raw) <= 8)
        return data[:size], raw
    _require(
        5 <= len(raw) <= 11 and sum(raw[:-1]) & 255 == raw[-1],
        "Неверная длина или контрольная сумма K-Line.",
    )
    if protocol == "3":
        _require(raw[:2] == b"\x48\x6b")
    else:
        _require(raw[0] & 0xC0 in (0x80, 0xC0) and raw[1] == 0xF1)
        _require(raw[0] & 0x3F == len(raw) - 4)
    return data[4:6], raw[3:-1]


def _isotp(frames):
    """Ровно одно сообщение ISO-TP конкретного адреса. Заполнитель вне длины."""
    first = frames[0]
    if 1 <= first[0] <= 7:
        _require(len(frames) == 1 and len(first) > first[0])
        return first[1 : 1 + first[0]]
    _require(first[0] >> 4 == 1 and len(first) == 8)
    length = ((first[0] & 15) << 8) + first[1]
    _require(8 <= length <= 512)
    data = bytearray(first[2:])
    for index, frame in enumerate(frames[1:], 1):
        need = length - len(data)
        _require(
            need > 0 and frame[0] == 0x20 + index % 16,
            "Нарушена последовательность кадров CAN.",
        )
        _require(len(frame) >= 1 + min(need, 7))
        data.extend(frame[1 : 1 + need])
    _require(len(data) == length, "Не все кадры CAN получены.")
    return bytes(data)


def _dtcs(payloads, can):
    if can:
        data = payloads[0]
        _require(
            len(data) >= 2 and len(data) == 2 + data[1] * 2,
            "Число кодов в ответе не совпадает с длиной.",
        )
        pairs = data[2:]
    else:
        # В старых протоколах без счётчика идут три пары в сообщении.
        _require(all(len(p) == 7 for p in payloads))
        pairs = b"".join(p[1:] for p in payloads)
    codes = []
    padding = False
    for i in range(0, len(pairs), 2):
        high, low = pairs[i : i + 2]
        if high == low == 0:
            _require(not can)
            padding = True
        else:
            _require(not padding)
            codes.append(_code(high, low))
    _require(len(set(codes)) == len(codes), "Повтор кодов в ответе блока.")
    return {"status": "ok" if codes else "empty", "value": codes}


def _decode(request, payloads, can):
    query = bytes.fromhex(request)
    data = payloads[0]
    if data[0] == 0x7F:
        _require(len(payloads) == 1 and len(data) == 3 and data[1] == query[0])
        _require(
            data[2] in (0x11, 0x12, 0x31),
            "Блок не завершил запрос или отказал в чтении.",
        )
        return {"status": "rejected", "nrc": f"{data[2]:02X}"}
    prefix = bytes([query[0] + 0x40]) + query[1:]
    _require(
        all(p.startswith(prefix) for p in payloads),
        "Ответ относится к другому запросу или стоп-кадру.",
    )
    if request in CODES:
        return _dtcs(payloads, can)
    _require(len(payloads) == 1)
    value = data[len(prefix) :]
    if request == FREEZE_MAP:
        _require(len(value) == 4)
        return {"status": "ok", "value": int.from_bytes(value, "big")}
    if request == TRIGGER:
        _require(len(value) == 2)
        if value == b"\x00\x00":
            return {"status": "no_frame"}
        return {"status": "ok", "value": _code(*value)}
    pid = query[1]
    _require(len(value) == (2 if pid == 0x0C else 1))
    number = int.from_bytes(value, "big")
    if pid == 0x0C:
        number /= 4
    elif pid == 0x05:
        number -= 40
    return {"status": "ok", "value": number, "unit": UNITS[pid]}


def decode_blocks(request, lines, protocol, expected):
    """Не переносим данные одного блока на другой даже при общем запросе."""
    _require(request in REQUESTS and expected and lines)
    can = protocol in ("6", "7", "8", "9")
    frames = defaultdict(list)
    raw = defaultdict(list)
    for line in lines:
        address, data = _frame(line, protocol)
        _require(address in expected, "Неожиданный адрес ответа. Опрос остановлен.")
        frames[address].append(data)
        raw[address].append(line)
    blocks = []
    for address in sorted(expected):
        if address not in frames:
            blocks.append({"address": address, "status": "missing", "raw": []})
            continue
        chunks = frames[address]
        result = _decode(request, [_isotp(chunks)] if can else chunks, can)
        blocks.append({"address": address, "raw": raw[address], **result})
    return blocks
