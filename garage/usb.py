"""Общий жизненный цикл USB-порта и отдельная проверка идентификатора адаптера."""

import re
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from importlib import import_module
from threading import Event, Lock
from time import monotonic

from . import adapter_check as observation

BAUDS = (9600, 19200, 38400, 57600, 115200, 230400)
TIMEOUT = 2.0
MAX_BYTES = 256
_LOCAL = re.compile(
    r"COM[1-9][0-9]{0,3}|/dev/tty(?:USB|ACM)[0-9]{1,4}|"
    r"/dev/cu\.(?:usbserial|usbmodem|wchusbserial)[A-Za-z0-9_.-]{0,64}"
)
_VERSION = re.compile(
    r"ELM327 *V?([0-9]{1,2}\.[0-9]{1,2}(?:\.[0-9]{1,2})?[A-Z]?)", re.I
)


class UsbError(Exception):
    """Только подготовленное сообщение. Исключения драйвера могут содержать личные данные."""

    def __init__(self, message, *, status="error"):
        super().__init__(message)
        self.status = status


class CloseError(UsbError):
    """Проблему закрытия нужно показать даже после отмены."""


@dataclass(frozen=True)
class Port:
    name: str
    # Для сверки при повторном перечислении. Не показываем и не сохраняем.
    identity: tuple = field(repr=False)


def _driver():
    # Отдельный модуль с необязательной зависимостью нужен лишь по действию
    # пользователя. Имя модуля не берётся из файла, настроек или аргументов.
    try:
        return import_module("garage_usb")
    except (ImportError, OSError, AttributeError):
        raise UsbError(
            "Для USB нужен pySerial 3.5. Установите его по инструкции из README."
        ) from None


def _local(name):
    return type(name) is str and _LOCAL.fullmatch(name) is not None


def available_ports() -> tuple[Port, ...]:
    """Только список ОС. Ни один порт для обнаружения адаптера не открывается."""
    try:
        entries = list(_driver().ports())
    except (OSError, ValueError, TypeError, RuntimeError):
        raise UsbError(
            "Не удалось получить список портов. Проверьте драйвер USB."
        ) from None
    names = Counter(p.device for p in entries if _local(p.device))
    found = []
    for item in entries:
        name = item.device
        if not _local(name) or names[name] != 1:
            continue
        # Не предлагаем системные или Bluetooth-порты без признаков USB.
        if getattr(item, "vid", None) is None or getattr(item, "pid", None) is None:
            continue
        identity = (
            item.vid,
            item.pid,
            getattr(item, "serial_number", None),
            getattr(item, "location", None),
            getattr(item, "interface", None),
        )
        found.append(Port(name, identity))
    return tuple(sorted(found, key=lambda p: (len(p.name), p.name)))


def _parse(data: bytes) -> str:
    payload, prompt, tail = data.partition(b">")
    if not prompt or tail.strip(b" \r\n") or re.search(rb"[^ -~\r\n]", payload):
        raise UsbError("Некорректный ответ адаптера. Проверьте выбор порта и скорость.")
    lines = [s.strip() for s in payload.decode("ascii").splitlines() if s.strip()]
    if lines and lines[0].upper() in ("ATI", "AT I"):
        lines.pop(0)
    match = _VERSION.fullmatch(lines[0]) if len(lines) == 1 else None
    if not match:
        raise UsbError("Получен ответ, но версия ELM327 не подтверждена.")
    return "ELM327 v" + match[1]


def _check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise UsbError("Проверка отменена.", status="cancelled")


def _identify(device, cancel) -> str:
    device.reset_input_buffer()
    _check_cancel(cancel)
    # Проверка адаптера ограничена ATI. Согласие на неё не разрешает опрос ЭБУ.
    observation.begin("ATI")
    if device.write(b"ATI\r") != 4:
        raise UsbError("Запрос передан не полностью. Повтор отключён.")
    try:
        version = _parse(_response(device, cancel, TIMEOUT, MAX_BYTES))
        observation.accepted(version)
        return version
    except UsbError as exc:
        exc.probe_sent = True
        raise


def _response(device, cancel, timeout, limit) -> bytes:
    deadline = monotonic() + timeout
    data = bytearray()
    while monotonic() < deadline:
        _check_cancel(cancel)
        part = device.read(64)
        _check_cancel(cancel)
        if monotonic() > deadline:
            break
        data.extend(part)
        if len(data) > limit:
            raise UsbError("Ответ адаптера слишком длинный.")
        if b">" in part:
            observation.received()
            return bytes(data)
    if data:
        raise UsbError(
            f"Ответ не завершён за {timeout:g} с. Нет приглашения >.", status="timeout"
        )
    raise UsbError(
        f"За {timeout:g} с нет ответа. Проверьте питание адаптера и скорость по инструкции.",
        status="timeout",
    )


@contextmanager
def _once(device, name, cancel):
    try:
        device.port = name
        device.dtr = False
        device.rts = False
        _check_cancel(cancel)
        try:
            device.open()
        except (OSError, ValueError) as exc:
            code = getattr(exc, "winerror", None)
            if code in (32, 33):
                raise UsbError(
                    "Порт занят другой программой.", status="occupied"
                ) from None
            if isinstance(exc, PermissionError):
                raise UsbError(
                    "Доступ к порту запрещён. Проверьте права и не занят ли порт другой программой.",
                    status="access" if code == 5 or exc.errno == 13 else "busy",
                ) from None
            if isinstance(exc, ValueError) and "baud" in str(exc).lower():
                raise UsbError(
                    "Драйвер отклонил скорость порта.", status="speed"
                ) from None
            raise UsbError(
                "Не удалось открыть выбранный порт. Он занят, отключён или доступ запрещён.",
                status="open",
            ) from None
        if not device.is_open:
            raise UsbError("Драйвер не подтвердил открытие порта.")
        _check_cancel(cancel)
        yield device
    finally:
        try:
            device.close()
            if device.is_open:
                raise CloseError("Закрытие порта не подтверждено. Прекратите проверку.")
        except (OSError, ValueError):
            raise CloseError("Не удалось закрыть порт. Прекратите проверку.") from None


def _validate(selection, baud, confirmed):
    if confirmed is not True:
        raise UsbError("Сначала подтвердите разовую проверку адаптера.")
    name = selection.name if isinstance(selection, Port) else selection
    if not _local(name) or type(baud) is not int or baud not in BAUDS:
        raise UsbError("Выберите локальный USB-порт и скорость из списка.")
    return name


_owner = Lock()


@contextmanager
def _connection(selection, baud, confirmed, cancel):
    if not _owner.acquire(blocking=False):
        raise UsbError("Другой сеанс уже использует адаптер.")
    try:
        with _usb_connection(selection, baud, confirmed, cancel) as device:
            yield device
    finally:
        _owner.release()


@contextmanager
def _usb_connection(selection, baud, confirmed, cancel):
    name = _validate(selection, baud, confirmed)
    _check_cancel(cancel)
    current = next((p for p in available_ports() if p.name == name), None)
    if current is None or (isinstance(selection, Port) and selection != current):
        raise UsbError("Порт отсутствует или устройство изменилось. Обновите список.")
    _check_cancel(cancel)
    try:
        device = _driver().device(baud)
        with _once(device, name, cancel):
            yield device
    except (OSError, ValueError):
        raise UsbError(
            "Сбой обмена с адаптером. Проверьте кабель, питание и драйвер."
        ) from None


def inspect_adapter(selection: Port, baud: int, *, confirmed=False, cancel=None):
    """Отдельное согласие на три локальные команды. Поиска протокола нет."""
    if not isinstance(selection, Port):
        raise UsbError("Сначала выберите устройство из списка.")
    values = {}
    with _connection(selection, baud, confirmed, cancel) as device:
        values["ATI"] = _identify(device, cancel)
        for command, wire, pattern in (
            ("ATRV", b"ATRV\r", r"[0-9]{1,2}\.[0-9]V"),
            ("ATDPN", b"ATDPN\r", r"A?[0-9ABC]"),
        ):
            _check_cancel(cancel)
            observation.begin(command)
            if device.write(wire) != len(wire):
                raise UsbError("Запрос передан не полностью. Повтор отключён.")
            data = _response(device, cancel, TIMEOUT, MAX_BYTES)
            payload, prompt, tail = data.partition(b">")
            if not prompt or tail.strip(b" \r\n") or re.search(rb"[^ -~\r\n]", payload):
                raise UsbError("Нарушена синхронизация ответа адаптера.")
            lines = [
                s.strip().upper()
                for s in payload.decode("ascii").splitlines()
                if s.strip()
            ]
            if lines and lines[0].replace(" ", "") == command:
                lines.pop(0)
            if len(lines) != 1:
                raise UsbError("Нарушен формат сообщения адаптера.")
            answer = lines[0]
            if answer.startswith(("AT", "ELM327", "41 ")) or (
                command == "ATRV" and re.fullmatch("A[0-9ABC]", answer)
            ):
                raise UsbError("Нарушена синхронизация ответа адаптера.")
            if answer == "?":
                observation.accepted(status="unsupported")
                values[command] = "?"
            elif re.fullmatch(pattern, answer):
                observation.accepted(answer)
                values[command] = answer
            else:
                observation.accepted(status="format")
                values[command] = None
    return values


def check_adapter(
    selection: Port | str,
    baud: int,
    *,
    confirmed: bool = False,
    cancel: Event | None = None,
) -> str:
    """Одно подтверждение, один выбранный порт, один запрос и обязательное закрытие."""
    with _connection(selection, baud, confirmed, cancel) as device:
        version = _identify(device, cancel)
        name = device.port
    return (
        f"{name} · {baud} бит/с · Адаптер сообщил {version}\n"
        "Адаптер ответил на ATI. Порт закрыт.\n"
        "Подлинность устройства и связь с автомобилем не проверены."
    )
