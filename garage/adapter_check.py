"""Наблюдаем уже разрешённые обмены. Здесь нет ни порта, ни команд на отправку."""

from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from statistics import median
from time import monotonic

SOURCE = {"usb": "USB", "model": "Программная модель · синтетические данные"}
MODES = {
    "probe": "Быстрая проверка",
    "info": "Сведения адаптера",
    "supported": "Поддержка параметров",
    "basic": "Данные двигателя",
    "monitor": "Мониторинг",
}
SETUP = ("ATD", "ATM0", "ATS1", "ATH1", "ATCAF1", "ATSP0")
ISSUES = {
    "format": "Ошибка формата",
    "unsupported": "Команда отклонена (?)",
    "timeout": "Тайм-аут",
    "prompt": "Тайм-аут · нет приглашения >",
    "nodata": "Нет данных (NO DATA)",
    "unable": "Связь не установлена",
    "cancelled": "Проверка отменена",
    "close": "Закрытие порта не подтверждено",
    "changed": "Порт пропал или устройство изменилось",
    "driver": "Драйвер недоступен",
    "busy": "Порт занят или доступ запрещён",
    "occupied": "Порт занят другой программой",
    "access": "Доступ запрещён",
    "open": "Не удалось открыть порт",
    "speed": "Скорость отклонена драйвером",
    "lock": "Другой сеанс использует адаптер",
    "write": "Запрос передан не полностью",
    "transport": "Сбой обмена",
    "checksum": "Ошибка контрольной суммы",
    "mismatch": "Протокол не соответствует кадру",
    "journal": "Журнал недоступен",
    "error": "Проверка прервана",
}
RESULT = {
    **ISSUES,
    "ok": "Ответ принят",
    "empty": "Кодов нет",
    "missing": "Нет ответа блока",
    "rejected": "Блок отказал",
    "no_frame": "Стоп-кадра нет",
    "partial": "Неполный ответ",
}


@dataclass
class Exchange:
    command: str
    start: float
    sample: bool = False
    pause: float | None = None
    ms: float | None = None
    interrupted_at: float | None = None
    status: str = ""
    value: str = ""
    blocks: dict = field(default_factory=dict)


@dataclass
class Check:
    mode: str
    baud: int
    source: str = "usb"
    date: str = field(
        default_factory=lambda: (
            datetime.now().astimezone().isoformat(timespec="microseconds")
        )
    )
    sid: int | None = None
    started: str = ""
    protocol: str = ""
    isotp: bool = False
    requested: tuple = ()
    interval: int = 250
    outcome: str = "ok"
    issue: str = ""
    events: list[Exchange] = field(default_factory=list)

    def event(self, command):
        return next((e for e in self.events if e.command == command), None)

    @property
    def addresses(self):
        page = self.event("0100")
        return tuple(sorted(page.blocks)) if page else ()


class Observation:
    def __init__(self, check):
        self.check = check
        self.zero = monotonic()
        self.pending = self.pause = self.waiting = None


_active = ContextVar("adapter_observation", default=None)


def observe(check, task):
    token = _active.set(Observation(check))
    try:
        try:
            result = task()
        except Exception as exc:
            failed(exc)
            raise
        if getattr(result, "status", None) in ("partial", "cancelled", "error"):
            check.outcome = result.status
        elif any(e.status != "ok" for e in check.events):
            check.outcome = "partial"
        return result
    finally:
        _active.reset(token)


def link(session):
    if obs := _active.get():
        check = obs.check
        check.sid, check.started = session.session_id, session.started
        check.requested = tuple(session.requested)
        check.mode = (
            "monitor" if session.duration else "basic" if session.basic else "supported"
        )


def begin(command, *, sample=False, addresses=()):
    if obs := _active.get():
        event = Exchange(
            command,
            round(monotonic() - obs.zero, 6),
            sample,
            obs.pause if sample else None,
        )
        event.blocks = dict.fromkeys(sorted(addresses), "missing")
        obs.pause = None
        obs.pending = event
        obs.check.events.append(event)


def received():
    if (obs := _active.get()) and (e := obs.pending):
        e.ms = max(0, round((monotonic() - obs.zero - e.start) * 1000, 3))


def waiting(done=False):
    if obs := _active.get():
        if done and obs.waiting is not None:
            obs.pause = round((monotonic() - obs.waiting) * 1000, 3)
            obs.waiting = None
        else:
            obs.waiting = monotonic()


def accepted(value="", status="ok", blocks=None):
    if (obs := _active.get()) and (e := obs.pending):
        e.status, e.value = status, value
        if blocks is not None:
            e.blocks = blocks
        obs.pending = None


def engine_reply(session, blocks=(), reply=None):
    if not (obs := _active.get()) or not (e := obs.pending):
        return
    check = obs.check
    if e.command == "ATDPN":
        if session.protocol in ("3", "4", "5", "6", "7", "8", "9") and check.addresses:
            check.protocol = session.protocol
        accepted(reply)
    elif e.command.startswith("AT"):
        accepted("OK")
    else:
        results = {b["address"]: b.get("status", "ok") for b in blocks if b["address"]}
        if check.protocol in ("6", "7", "8", "9") and any(
            b.get("status") == "ok" and len(b.get("raw", ())) > 1 for b in blocks
        ):
            check.isotp = True
        status = (
            "nodata"
            if reply == ["NO DATA"]
            else "partial"
            if any(v not in ("ok", "empty", "no_frame") for v in results.values())
            else "ok"
        )
        accepted(status=status, blocks=results)


def assembled():
    if (obs := _active.get()) and obs.check.protocol in ("6", "7", "8", "9"):
        obs.check.isotp = True


def failed(exc):
    if not (obs := _active.get()):
        return
    check = obs.check
    from .usb import CloseError

    if check.issue and not isinstance(exc, CloseError):
        return
    status = getattr(exc, "status", "error")
    # Только категория. Текст исключения никогда не попадает в снимок.
    if isinstance(exc, CloseError):
        issue = "close"
    elif status == "timeout":
        issue = "prompt" if "приглашения" in str(exc) else "timeout"
    elif status in ISSUES and status != "error":
        issue = status
    else:
        issue = next(
            (
                key
                for fragment, key in (
                    ("контрольная сумма", "checksum"),
                    ("контрольной сумм", "checksum"),
                    ("соответствует", "mismatch"),
                    ("устройство изменилось", "changed"),
                    ("не полностью", "write"),
                    ("Передача прервана", "write"),
                    ("Другой сеанс", "lock"),
                    ("занят", "busy"),
                    ("pySerial", "driver"),
                    ("список портов", "driver"),
                    ("Драйвер", "driver"),
                    ("Сбой обмена", "transport"),
                    ("Журнал", "journal"),
                    ("сохранить итог", "journal"),
                )
                if fragment in str(exc)
            ),
            "format" if obs.pending else "error",
        )
    if obs.pending:
        if obs.pending.ms is None:
            obs.pending.interrupted_at = round(monotonic() - obs.zero, 6)
        accepted(status=issue)
    check.issue = issue
    check.outcome = "cancelled" if issue == "cancelled" else "error"


def metrics(check):
    from .series import rate

    rows = [e for e in check.events if e.sample]
    durations = [e.ms for e in rows if e.ms is not None]
    pauses = [e.pause for e in rows[1:] if e.pause is not None]
    points = {}
    for e in rows:
        for addr, state in e.blocks.items():
            points.setdefault((e.command, addr), []).append(
                (
                    e.start + (e.ms or 0) / 1000,
                    1 if e.ms is not None and state == "ok" else None,
                )
            )
    end = None
    if rows:
        last = rows[-1]
        end = (
            last.start + last.ms / 1000 if last.ms is not None else last.interrupted_at
        )
    return dict(
        complete=len(durations),
        attempts=len(rows),
        timeouts=sum(e.status in ("timeout", "prompt") for e in rows),
        duration=round(end - rows[0].start, 6) if end is not None else None,
        median=median(durations) if durations else None,
        pauses=len(pauses),
        pause=sum(pauses),
        points={
            k: (
                sum(v is not None for t, v in values),
                sum(v is None for t, v in values),
                rate(values),
            )
            for k, values in points.items()
        },
    )


NEED_CONDITIONS = "Для корректного сравнения укажите, был ли двигатель прогрет и в каком режиме он работал во время обеих проверок."
DIFFERENT_CONDITIONS = "Не совпадают условия и режим работы двигателя."


def known_conditions(pair):
    from .review import MODE, PHASE

    return (
        isinstance(pair, (tuple, list))
        and len(pair) == 2
        and all(
            isinstance(v, str) and v and v in options
            for v, options in zip(pair, (PHASE, MODE))
        )
    )


def compare(a, b, vehicle_a, vehicle_b, conditions_a=None, conditions_b=None):
    if a.source != b.source:
        return "Разные источники данных."
    if a.mode != "monitor" or b.mode != "monitor":
        return "Нужны две записи мониторинга."
    if not vehicle_a or vehicle_a != vehicle_b:
        return "Нужна привязка обеих проверок к одной машине."
    if a.sid is not None and a.sid == b.sid:
        return "Выберите две разные записи."
    if not a.protocol or a.protocol != b.protocol or not a.addresses or not b.addresses:
        return "Протоколы различаются или не подтверждены."
    if a.addresses != b.addresses:
        return "Разные адреса блоков."
    if a.requested != b.requested:
        return "Разные наборы запросов."
    if a.baud != b.baud:
        return "Разные скорости порта."
    if a.interval != b.interval:
        return "Разные интервалы опроса."
    x, y = metrics(a), metrics(b)
    if x["points"].keys() != y["points"].keys():
        return "Не совпадают запрошенные параметры по адресам."
    if not known_conditions(conditions_a) or not known_conditions(conditions_b):
        return NEED_CONDITIONS
    if tuple(conditions_a) != tuple(conditions_b):
        return DIFFERENT_CONDITIONS
    if not any(
        x["points"][k][2] is not None and y["points"][k][2] is not None
        for k in x["points"]
    ):
        return "Недостаточно данных для сравнения частот."
    return ""
