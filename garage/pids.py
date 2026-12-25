"""Разбор ответов режима 01 о поддержке PID. Не формирует команды."""

import re
from dataclasses import dataclass

from .usb import UsbError

PROTOCOLS = {
    "1": "SAE J1850 PWM",
    "2": "SAE J1850 VPW",
    "3": "ISO 9141-2",
    "4": "ISO 14230-4 KWP · медленная инициализация",
    "5": "ISO 14230-4 KWP · быстрая инициализация",
    "6": "ISO 15765-4 CAN · 11 бит · 500 кбит/с",
    "7": "ISO 15765-4 CAN · 29 бит · 500 кбит/с",
    "8": "ISO 15765-4 CAN · 11 бит · 250 кбит/с",
    "9": "ISO 15765-4 CAN · 29 бит · 250 кбит/с",
}
KEY_PIDS = {
    0x0C: "Обороты двигателя",
    0x05: "Температура охлаждающей жидкости",
    0x0D: "Скорость",
}
OTHER_PIDS = {
    0x01: "Состояние проверок с момента сброса ошибок",
    0x02: "Код, вызвавший запись стоп-кадра",
    0x03: "Состояние топливной системы",
    0x04: "Расчётная нагрузка двигателя",
    0x06: "Краткосрочная коррекция топлива, ряд 1",
    0x07: "Долгосрочная коррекция топлива, ряд 1",
    0x08: "Краткосрочная коррекция топлива, ряд 2",
    0x09: "Долгосрочная коррекция топлива, ряд 2",
    0x0A: "Давление топлива",
    0x0B: "Давление во впускном коллекторе",
    0x0E: "Угол опережения зажигания",
    0x0F: "Температура воздуха на впуске",
    0x10: "Массовый расход воздуха",
    0x11: "Положение дроссельной заслонки",
    0x1F: "Время с запуска двигателя",
    0x42: "Напряжение питания блока управления",
    0x5C: "Температура моторного масла",
}
_ERRORS = {
    "NO DATA": "Нет данных (NO DATA).",
    "UNABLE TO CONNECT": "Адаптер не установил связь.",
    "STOPPED": "Обмен прерван адаптером.",
    "?": "Адаптер не распознал команду.",
    "CAN ERROR": "Ошибка связи по CAN.",
    "BUS ERROR": "Ошибка шины.",
    "BUS INIT: ...ERROR": "Не удалось установить связь с шиной.",
}
_BAD = "Неверный формат ответа на запрос поддерживаемых параметров."


@dataclass(frozen=True)
class Page:
    address: str | None
    base: int
    mask: int
    raw: str
    protocols: str

    @property
    def pids(self) -> tuple[int, ...]:
        # Старший бит обозначает первый PID, младший — наличие следующей карты.
        return tuple(self.base + n for n in range(1, 32) if self.mask & (1 << (32 - n)))

    @property
    def more(self) -> bool:
        return bool(self.mask & 1)


def lines(request: str, data: bytes, *, allow_no_data=False) -> list[str]:
    payload, prompt, tail = data.partition(b">")
    if not prompt or tail.strip(b" \r\n") or re.search(rb"[^ -~\r\n]", payload):
        raise UsbError("Нарушен формат сообщения адаптера.")
    result = []
    echo_allowed = True
    for line in payload.decode("ascii").splitlines():
        line = line.strip().upper()
        if not line:
            continue
        if echo_allowed and line.replace(" ", "") == request:
            echo_allowed = False
            continue
        echo_allowed = False
        if request.startswith("01") and not result:
            line = line.removeprefix("SEARCHING...").strip()
            if line in ("", "BUS INIT: OK", "BUS INIT: ...OK"):
                continue
        if line == "NO DATA" and allow_no_data:
            result.append(line)
            continue
        if line in _ERRORS:
            status = {
                "NO DATA": "nodata",
                "UNABLE TO CONNECT": "unable",
                "?": "unsupported",
            }.get(line, "error")
            raise UsbError(_ERRORS[line], status=status)
        result.append(line)
    if not result:
        raise UsbError("Ответ не содержит данных.")
    return result


def _page(line: str, base: int) -> Page:
    value = line.replace(" ", "")
    if not re.fullmatch(r"[A-F0-9]+", value):
        raise UsbError(_BAD)
    if " " in line and not re.fullmatch(
        r"(?:[A-F0-9]{2,3}|[A-F0-9]{8})(?: +[A-F0-9]{2})+", line
    ):
        raise UsbError(_BAD)

    address = None
    protocols = "123456789"
    if len(value) == 12:
        payload = value
    elif len(value) in (17, 19, 22, 24):
        # Однокадровый ISO-TP. Длина данных 06, ещё один байт может быть заполнителем.
        length = 3 if len(value) in (17, 19) else 8
        address = value[:length]
        if length == 3 and re.fullmatch(r"7E[89A-F]", address):
            protocols = "68"
        elif length == 8 and address.startswith("18DAF1"):
            protocols = "79"
        else:
            raise UsbError("Неизвестный адрес ответа OBD-II.")
        if value[length : length + 2] != "06":
            raise UsbError("Неожиданная длина кадра CAN.")
        payload = value[length + 2 : length + 14]
    elif len(value) == 20:
        # С заголовками ELM показывает и байт контрольной суммы K-Line.
        raw = bytes.fromhex(value)
        if sum(raw[:-1]) & 255 != raw[-1]:
            raise UsbError("Неверная контрольная сумма ответа K-Line.")
        if raw[:2] == b"\x48\x6b":
            protocols = "3"
        elif raw[:2] in (b"\x86\xf1", b"\xc6\xf1"):
            protocols = "45"
        else:
            raise UsbError("Неизвестный заголовок K-Line.")
        address = value[4:6]
        payload = value[6:-2]
    else:
        raise UsbError(_BAD)

    if not payload.startswith(f"41{base:02X}"):
        raise UsbError("Ответ относится к другому запросу.")
    return Page(address, base, int(payload[4:], 16), line, protocols)


def parse_pages(base: int, reply: list[str]) -> list[Page]:
    if not reply or base not in range(0, 256, 32):
        raise UsbError(_BAD)
    pages = [_page(line, base) for line in reply]
    addresses = {p.address for p in pages}
    if len(addresses) != len(pages) or (len(pages) > 1 and None in addresses):
        raise UsbError("Нельзя однозначно разделить ответы блоков.")
    if not any(all(code in p.protocols for p in pages) for code in PROTOCOLS):
        raise UsbError("В ответах смешаны разные форматы шины.")
    if base == 0xE0 and any(p.more for p in pages):
        raise UsbError("Индекс параметра выходит за пределы одного байта.")
    return pages


def protocol_code(reply: list[str]) -> str:
    if len(reply) != 1 or not re.fullmatch(r"A?[1-9]", reply[0]):
        raise UsbError("Адаптер не подтвердил установленный протокол.")
    return reply[0][-1]
