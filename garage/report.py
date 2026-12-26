"""Сопоставление двух выбранных отметок без привязки к окну или экспорту."""

from dataclasses import dataclass

from . import PROFILES
from .decoder import REQUESTS, Reading
from .display import FAILURES, NAMES, UNITS
from .library import Trip
from .source import Frame
from .workshop import WORK_TYPES, number

GROUPS = {"03": "сохранённый", "07": "ожидающий", "0A": "постоянный"}
AUDIENCES = {"owner": "Для владельца", "service": "Для сервиса"}


@dataclass(frozen=True)
class Observation:
    profile: str
    source: str
    ecu: str
    frame: Frame
    freeze: str | None

    @property
    def codes(self) -> dict[str, tuple[str, ...]]:
        groups = {}
        for reading in self.frame.readings:
            if reading.q in GROUPS and reading.status == "ok":
                for code in reading.value:
                    modes = groups.setdefault(code, [])
                    if reading.q not in modes:
                        modes.append(reading.q)
        return {code: tuple(modes) for code, modes in groups.items()}

    @property
    def complete_codes(self) -> bool:
        return all(r.status == "ok" for r in self.frame.readings if r.q in GROUPS)

    @property
    def missing(self) -> tuple[Reading, ...]:
        return tuple(r for r in self.frame.readings if r.status != "ok")


def observe(trip: Trip, seconds: int | None = None) -> Observation:
    """В отчёт попадают только нужные данные. Путь и исходный JSON не сохраняются."""
    rec = trip.record
    frame = rec.at(seconds)
    data = trip.freeze
    freeze = None
    if data and data["code"] in (frame.readings[3].value or ()):
        freeze = (
            f"{data['code']} · {number(data['rpm'])} об/мин · "
            f"{data['coolant_c']} °C · {data['speed_kmh']} км/ч"
        )
    return Observation(rec.profile, rec.source, rec.ecu, frame, freeze)


@dataclass(frozen=True)
class Change:
    code: str
    kind: str
    before: tuple[str, ...]
    after: tuple[str, ...]


@dataclass(frozen=True)
class Report:
    before: Observation
    after: Observation
    changes: tuple[Change, ...]
    maintenance: str
    same_trip: bool

    @property
    def unavailable(self) -> tuple[str, ...]:
        return tuple(
            f"{side} · {NAMES[r.q]} — {FAILURES[r.status].lower()}"
            for side, obs in (("А", self.before), ("Б", self.after))
            for r in obs.missing
        )


def nearest(reminders: dict[str, int] | None) -> str:
    if reminders is None:
        return "Журнал обслуживания не подключён."
    if not reminders:
        return "В учебном журнале этой машины пока нет напоминаний."
    if any(
        k not in WORK_TYPES or type(v) is not int or v <= 0
        for k, v in reminders.items()
    ):
        raise ValueError("Неверная запись в журнале обслуживания.")
    km = min(reminders.values())
    jobs = ", ".join(k for k in WORK_TYPES if reminders.get(k) == km)
    return f"{number(km)} км · {jobs}. Отметка по учебному журналу владельца."


def compare_sessions(
    before: Observation,
    after: Observation,
    *,
    reminders: dict[str, int] | None = None,
    same_trip: bool = False,
) -> Report:
    if before.profile != after.profile or before.profile not in PROFILES:
        raise ValueError("Выберите два сеанса одной машины.")
    if before.source != after.source or before.source != "simulator":
        raise ValueError("Допустимы только два сеанса симулятора.")
    if before.ecu != after.ecu or before.ecu != "test-engine":
        raise ValueError("Сравнивать можно только записи одного учебного блока.")
    for obs in (before, after):
        if tuple(r.q for r in obs.frame.readings) != REQUESTS:
            raise ValueError("Состав запросов не соответствует записи Garage Lab.")
    if same_trip and before.frame.seconds == after.frame.seconds:
        raise ValueError("Выберите другую поездку или другую отметку времени.")

    first, second = before.codes, after.codes
    changes = []
    for code in sorted(first.keys() | second.keys()):
        old, new = first.get(code, ()), second.get(code, ())
        if old and new:
            kind = "repeated"
        elif new:
            kind = "new" if before.complete_codes else "unknown_before"
        else:
            kind = "not_observed" if after.complete_codes else "unknown_after"
        changes.append(Change(code, kind, old, new))
    return Report(before, after, tuple(changes), nearest(reminders), same_trip)


def _measurement(value: int | float) -> str:
    # Обороты могут иметь шаг 0,25. Не округляем их до десятых.
    return f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")


def result(r: Reading) -> str:
    if r.status != "ok":
        return FAILURES[r.status]
    if r.q in UNITS:
        return f"{_measurement(r.value)} {UNITS[r.q]}"
    return ", ".join(r.value) or "Кодов нет"


def delta(first: Reading, second: Reading) -> str:
    if first.status != "ok" or second.status != "ok":
        return "—"
    diff = second.value - first.value
    sign = "+" if diff > 0 else ""
    return f"{sign}{_measurement(diff)} {UNITS[first.q]}"


def response(item: Reading) -> str:
    # Не переносим произвольный текст из повреждённых ответов в отчёт.
    if item.status == "ok":
        return item.raw
    if item.status == "nodata":
        return "NO DATA"
    return "—"


def change_text(item: Change) -> str:
    old = ", ".join(GROUPS[q] for q in item.before)
    new = ", ".join(GROUPS[q] for q in item.after)
    if item.kind == "repeated":
        transition = old if old == new else f"{old} → {new}"
        return f"Повторный · {transition}"
    if item.kind == "new":
        return f"Новый · {new}"
    if item.kind == "not_observed":
        return f"Был в А ({old}), в Б не обнаружен"
    if item.kind == "unknown_before":
        return f"Есть в Б ({new}). Неизвестно, был ли в А"
    return f"Был в А ({old}). Повтор в Б проверить не удалось"


def conclusion(report: Report) -> str:
    if all(r.status == "timeout" for r in report.after.frame.readings):
        return "В сеансе Б блок не ответил. Наличие кодов неизвестно."
    if report.changes:
        if not report.after.complete_codes:
            return "В сеансе Б доступны не все списки кодов."
        if not report.after.codes:
            return "В сеансе Б три списка кодов пусты. Это не подтверждает устранение причины."
        if not report.before.complete_codes:
            return "В сеансе Б есть коды. В сеансе А часть проверок недоступна."
        if any(c.kind == "new" for c in report.changes):
            return "В сеансе Б есть коды, которых не было в сеансе А."
        if len(report.changes) == 1:
            item = report.changes[0]
            if item.before == ("07",) and item.after == ("03",):
                return f"Блок сохранил код {item.code}, который раньше ожидал подтверждения."
            return f"Код {item.code} есть в обоих сеансах."
        return "В обоих сеансах есть совпадающие коды двигателя."
    if not report.after.complete_codes or not report.before.complete_codes:
        return "Данных недостаточно для полного сравнения кодов."
    return "В обоих сеансах блок вернул три пустых списка кодов."


def discussion(report: Report) -> str:
    items = []
    if report.unavailable:
        items.append(
            "Уточните, почему недоступны отмеченные проверки и можно ли их повторить."
        )
    if report.changes:
        from .codes import catalog

        book = catalog()
        if book.warning:
            items.append(book.warning)
        for change in report.changes:
            entry = book.resolve(change.code)
            items.append(f"{entry.code} · {entry.summary}.")
        items.append(
            "Уточните расшифровку кодов для конкретного блока и условия их появления."
        )
    if not items:
        items.append(
            "Если есть жалобы, опишите мастеру, когда они проявляются. Пустые списки кодов не исключают других неисправностей."
        )
    return " ".join(items)
