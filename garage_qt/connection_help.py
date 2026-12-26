"""Подсказки по списку ОС. Выбор и разрешение остаются у пользователя."""

from hashlib import sha256

from garage import diagnostic_log, history, results
from garage.usb import BAUDS, UsbError

SETS = {
    "Обороты и прогрев": (12, 5, 31),
    "Питание блока": (66, 12),
    "Работа под нагрузкой": (4, 12, 17, 11, 16),
    "Топливные коррекции": (6, 7, 3, 12),
    "Общий набор": (12, 5, 13, 66, 6, 7, 4, 15),
}


def device_key(port):
    """Только однозначная модель и заводской номер. Номер COM ничего не доказывает."""
    if len(port.identity) < 3:
        return None
    vid, pid, serial = port.identity[:3]
    if (
        type(vid) is not int
        or type(pid) is not int
        or not isinstance(serial, str)
        or not serial.strip()
    ):
        return None
    return "usbRates/" + sha256(f"{vid}/{pid}/{serial}".encode()).hexdigest()


def verified_key(d, p):
    key = device_key(p)
    if (
        key
        and not d.parent().private
        and sum(device_key(port) == key for port in d.ports) == 1
    ):
        return key


def suggest(d):
    i = d.port.currentIndex()
    if not 0 <= i < len(d.ports):
        return
    key = verified_key(d, d.ports[i])
    value = d.parent().settings.value(key) if key else None
    if not d.owner_mode and d.baud.currentIndex() >= 0 and not d.auto_rate:
        return
    index = next((i for i, n in enumerate(BAUDS) if str(n) == value or n == value), -1)
    d.baud.setCurrentIndex(index)
    d.auto_rate = index >= 0
    if d.baud.currentIndex() != -1:
        d.result.setPlainText(
            "Предложена ранее проверенная скорость этого устройства. Сверьте выбор перед проверкой."
        )


def remember(d):
    p, rate = d.verified
    key = verified_key(d, p)
    if key:
        d.parent().settings.setValue(key, rate)


def found(d, ports):
    new = [p for p in ports if d.prior_ports is not None and p not in d.prior_ports]
    d.ports = ports
    for p in ports:
        title = p.name
        if len(p.identity) >= 2 and all(type(i) is int for i in p.identity[:2]):
            title += f" · USB {p.identity[0]:04X}:{p.identity[1]:04X}"
        d.port.addItem(title if not d.parent().expert else p.name)
    d.port.setCurrentIndex(0 if len(ports) == 1 else -1)
    if not ports:
        return "Доступных портов нет. Подключите USB-адаптер, проверьте драйвер в диспетчере устройств и повторите поиск."
    msg = "Появились порты · " + ", ".join(p.name for p in new) + ". " if new else ""
    if len(ports) > 1:
        msg += (
            "Выберите порт вручную. Сравните список до и после подключения адаптера. "
        )
    if d.baud.currentIndex() < 0:
        msg += "Скорость указана в инструкции к адаптеру. Укажите её вручную."
    else:
        msg += "Предложена ранее проверенная скорость этого устройства. Сверьте выбор."
    return "Windows видит устройство. Связь пока не проверена. " + msg


def discovery(reason):
    r = history.Check(
        "attempt",
        None,
        "",
        "",
        "usb",
        "usb",
        "none",
        "error",
        None,
        "",
        None,
        None,
        origin="attempt",
        kind="attempt",
    )
    return diagnostic_log.Entry(r, discovery=reason)


def attempt(exc):
    session = getattr(exc, "attempt", None)
    events = tuple(session.events) if session else ()
    if not events and getattr(exc, "probe_sent", False):
        events = ({"request": "ATI", "status": exc.status},)
    if not events:
        return None
    r = history.Check(
        "attempt",
        None,
        "",
        session.started if session else "",
        "usb",
        "usb",
        "none",
        getattr(exc, "status", "error"),
        None,
        "",
        session.protocol if session else None,
        None,
        origin="attempt",
        kind="attempt",
    )
    if session and session.snapshot:
        import json
        from dataclasses import replace

        from garage import usb_report

        try:
            doc = usb_report.session_data(
                dict(
                    details=json.dumps(session.details()),
                    protocol=session.protocol,
                    profile=None,
                    status="error",
                    version=session.version,
                )
            )
            r = replace(
                r, result=results.from_document(doc, self_tests=session.test_reply)
            )
        except (ValueError, TypeError, UsbError):
            pass
    return diagnostic_log.Entry(r, events=events)


def failure(exc):
    if isinstance(exc, Exception):
        if "занят" in str(exc):
            return "Порт недоступен. Закройте другие программы диагностики и повторите проверку адаптера."
        session = getattr(exc, "attempt", None)
        if session and any(e["request"] == "0100" for e in session.events):
            return "Адаптер ответил. Автомобиль не ответил на все запросы. Проверка не завершена. Проверьте подключение и повторите шаг."
        if getattr(exc, "probe_sent", False):
            return "Адаптер не подтвердил связь. Сверьте скорость по инструкции и повторите проверку."
    return str(exc)
