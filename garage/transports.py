"""Разделение обнаружения и обмена. SPP и BLE работают только с моделью."""

from collections import Counter
import re
from .usb import UsbError, _check_cancel, available_ports


def discover(method):
    if method == "usb":
        return available_ports()
    raise UsbError("Реальное подключение Bluetooth не подтверждено для этого адаптера.")


def spp_candidates(records):
    """Только предоставленный список Windows. Не принимаем USB или безымянные COM."""
    records = list(records)
    names = Counter(item.device for item in records)
    return tuple(
        item.device
        for item in records
        if names[item.device] == 1
        and re.fullmatch("COM[1-9][0-9]{0,3}", item.device)
        and item.vid is None
        and item.pid is None
        and getattr(item, "hwid", "").upper().startswith("BTHENUM\\")
    )


class ModelChannel:
    """События виртуального устройства. Входное уведомление принадлежит одному открытию."""

    def __init__(self, method, responses, cancel=None):
        if method not in ("usb", "spp", "ble"):
            raise UsbError("Неизвестный способ подключения.")
        self.method = method
        self.responses = responses
        self.cancel = cancel
        self.epoch = 0
        self.opened = False
        self.buffer = bytearray()
        self.sent = []
        self.receiving = False

    def open(self):
        _check_cancel(self.cancel)
        if self.opened:
            raise UsbError("Канал занят.")
        self.epoch += 1
        self.opened = True
        self.reset_input_buffer()
        return self.epoch

    def reset_input_buffer(self):
        self.buffer.clear()
        self.receiving = False

    def close(self):
        self.opened = False
        self.reset_input_buffer()

    def notify(self, ticket, part):
        if ticket != self.epoch or not self.opened:
            return False
        _check_cancel(self.cancel)
        if not self.receiving or len(self.buffer) + len(part) > 2048:
            raise UsbError("Неожиданное уведомление.")
        self.buffer.extend(part)
        if b">" in self.buffer:
            self.receiving = False
        return True

    def write(self, wire):
        from .engine import _WIRE
        from .series import _WIRE as monitor

        _check_cancel(self.cancel)
        if not self.opened or self.buffer or self.receiving:
            raise UsbError("Канал не готов к отправке.")
        if wire not in (
            b"ATI\r",
            b"0900\r",
            b"0902\r",
            *_WIRE.values(),
            *monitor.values(),
        ):
            raise UsbError("Запрос вне списка чтения.")
        key = wire[:-1].decode("ascii")
        if key not in self.responses:
            raise UsbError("Нет заданного ответа модели.")
        self.sent.append(key)
        self.receiving = True
        data = self.responses[key]
        if data is not None:
            payload = wire + data + b"\r>"
            size = {"usb": 64, "spp": 9, "ble": 4}[self.method]
            for i in range(0, len(payload), size):
                self.notify(self.epoch, payload[i : i + size])
        return len(wire)

    def read(self, limit):
        _check_cancel(self.cancel)
        if not self.opened:
            raise UsbError("Соединение прервано.")
        part = bytes(self.buffer[:limit])
        del self.buffer[:limit]
        return part
