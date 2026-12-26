"""Один ограниченный опрос. Тот же разбор применяется при чтении файла."""

from dataclasses import dataclass, field

from .obd import CODES, FREEZE_MAP, FROZEN, LIVE, REQUESTS, TRIGGER, decode_blocks
from .pids import KEY_PIDS, PROTOCOLS, Page
from .usb import UsbError

_UNAVAILABLE = {
    "missing": "нет ответа этого блока",
    "nodata": "нет данных (NO DATA)",
    "empty": "кодов нет",
    "no_frame": "стоп-кадр не сохранён",
    "unsupported": "не заявлено блоком",
    "skipped": "не проверено",
}


@dataclass
class Snapshot:
    protocol: str
    pages: list[Page]
    results: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.pages or any(
            p.base or not p.address or self.protocol not in p.protocols
            for p in self.pages
        ):
            raise UsbError("Для базового чтения нужны протокол и адрес каждого блока.")

    def _value(self, command, address):
        return self.results.get(command, {}).get(address, {}).get("value")

    def expected(self, command):
        """Запрос общий. Ограничиваем его картой поддержки каждого ответившего блока."""
        selected = set()
        for page in self.pages:
            address = page.address
            if command in LIVE:
                if LIVE[command] in page.pids:
                    selected.add(address)
            elif command in CODES or command == FREEZE_MAP:
                selected.add(address)
            else:
                mask = self._value(FREEZE_MAP, address)
                if mask is None or not mask & (1 << 30):
                    continue
                if command == TRIGGER or (
                    self._value(TRIGGER, address)
                    and mask & (1 << (32 - FROZEN[command]))
                ):
                    selected.add(address)
        return selected

    def next_request(self):
        return next(
            (q for q in REQUESTS if q not in self.results and self.expected(q)), None
        )

    def record(self, command, reply):
        if command != self.next_request() or command is None:
            raise UsbError("Нарушен порядок базового чтения.")
        addresses = self.expected(command)
        if reply == ["NO DATA"]:
            blocks = [
                {"address": a, "status": "nodata", "raw": []} for a in sorted(addresses)
            ]
        else:
            blocks = decode_blocks(command, reply, self.protocol, addresses)
        self.results[command] = {b["address"]: b for b in blocks}
        return blocks

    @property
    def incomplete(self):
        return self.next_request() is not None or any(
            block["status"] in ("missing", "nodata", "rejected")
            for responses in self.results.values()
            for block in responses.values()
        )

    def _text(self, command, address):
        block = self.results.get(command, {}).get(address)
        if not block:
            status = "skipped" if address in self.expected(command) else "unsupported"
            return _UNAVAILABLE[status]
        status = block["status"]
        if status in _UNAVAILABLE:
            return _UNAVAILABLE[status]
        if status == "rejected":
            return f"блок отклонил запрос (код {block['nrc']})"
        value = block["value"]
        if command in CODES:
            return ", ".join(value)
        if command == TRIGGER:
            return value
        number = f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")
        return f"{number} {block['unit']}"

    def render(self):
        from .codes import catalog

        lines = ["Протокол — " + PROTOCOLS[self.protocol]]
        for page in self.pages:
            address = page.address
            lines.extend(["", f"Ответ {address} · Текущие показания"])
            for q, pid in LIVE.items():
                lines.append(f"{KEY_PIDS[pid]} — {self._text(q, address)}")
            lines.append("Коды неисправностей")
            for q, name in CODES.items():
                lines.append(f"{q}  {name} — {self._text(q, address)}")
                for code in self._value(q, address) or ():
                    book = catalog()
                    lines.append(
                        "Справка при формировании сводки · "
                        + code
                        + " · "
                        + book.resolve(code).summary
                    )
                    if book.warning:
                        lines.append(book.warning)
            lines.append("Стоп-кадр № 0")
            mask = self._value(FREEZE_MAP, address)
            if mask is None:
                lines.append("Список параметров — " + self._text(FREEZE_MAP, address))
            elif not mask & (1 << 30):
                lines.append(
                    "Блок не заявил параметр причины. Наличие кадра неизвестно."
                )
            else:
                lines.append("Причина — " + self._text(TRIGGER, address))
                if self._value(TRIGGER, address):
                    for q, pid in FROZEN.items():
                        lines.append(f"{KEY_PIDS[pid]} — {self._text(q, address)}")
        lines.extend(
            [
                "",
                "Код сам по себе не доказывает неисправность детали.",
                "С мастером стоит сверить коды, условия их появления и пропуски чтения.",
            ]
        )
        return "\n".join(lines)
