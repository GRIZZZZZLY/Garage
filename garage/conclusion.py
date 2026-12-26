"""Заключение по одной записи. Никаких запросов к автомобилю и записи данных."""

from dataclasses import dataclass

from . import obd, readiness, review
from .results import Issue, STATES

LIMIT = "Проверка по OBD-II не оценивает состояние всех систем автомобиля, включая механические узлы, тормоза и подвеску."
LAMP = "Блок сообщает состояние индикатора. Исправность лампы на панели не проверялась. Незавершённый самотест сам по себе не означает ошибку."
MONITOR = (
    "Записаны показания датчиков. Коды неисправностей в этой проверке не запрашивались."
)
UNKNOWN = "Для этого кода и блока пока нет подтверждённого описания"
MEANING = {
    "03": "Сохранённый код. Блок зарегистрировал событие. Одного кода недостаточно для установления причины.",
    "07": "Ожидающий код. Блок заметил отклонение, но неисправность ещё не подтверждена.",
    "0A": "Постоянный код. Запись может сохраняться после ремонта и сама по себе не подтверждает, что причина осталась.",
}
STATUS = {"03": "Сохранённый", "07": "Ожидающий", "0A": "Постоянный"}
LIVE = {
    "010C": "Обороты",
    "010D": "Скорость",
    "0105": "Температура охлаждающей жидкости",
}


def description(issue):
    return UNKNOWN if issue.definition.kind == "unknown" else issue.title


@dataclass(frozen=True)
class Coverage:
    address: str
    groups: tuple[tuple[str, str], ...]
    readings: tuple[str, ...]
    frame: str
    lamp: bool | None
    tests: tuple
    readiness_text: str

    @property
    def read(self):
        return sum(state in ("ok", "empty") for _, state in self.groups)

    @property
    def rows(self):
        return (
            tuple(text for text, _ in self.groups)
            + (self.readiness_text, self.frame)
            + self.readings
        )


@dataclass(frozen=True)
class Conclusion:
    source: str
    session_id: int | str
    date: str
    vehicle_id: int | str | None
    connection: str
    partial: bool
    blocks: tuple[Coverage, ...]
    issues: tuple[Issue, ...]
    gaps: tuple[str, ...]
    limitations: tuple[str, ...]
    title: str
    explanation: str
    step: str
    action: str

    @property
    def read(self):
        return sum(b.read for b in self.blocks)

    @property
    def counts(self):
        if not self.blocks:
            return self.explanation
        return f"Ответивших блоков · {len(self.blocks)}   /   Групп кодов прочитано · {self.read} из {3 * len(self.blocks)}   /   Записей с кодами · {len(self.issues)}"


def _coverage(b, gaps):
    groups = []

    def gap(text, priority=False):
        gaps.append((0 if priority else 1, f"Блок {b.address} · {text}"))

    for q, name in obd.CODES.items():
        f = b.get(q)
        text = (
            name
            + " · "
            + (f"получено кодов — {len(f.value)}" if f.status == "ok" else f.text)
        )
        groups.append((text, f.status))
        if f.status not in ("ok", "empty"):
            gap(text, True)
    readings = []
    for q in obd.LIVE:
        f = b.get(q)
        text = LIVE.get(q, q) + " · " + f.text
        if f.status != "ok":
            gap(text)
        else:
            readings.append(text)
    f = b.get("0101")
    lamp, tests = None, ()
    if f.status == "ok" and isinstance(f.value, readiness.Readiness):
        lamp, tests = f.value.lamp, f.value.tests
        message = (
            "Check Engine · "
            + ("включён" if lamp else "выключен")
            + " · Самотесты · "
            + f.value.progress
        )
    else:
        message = "Check Engine неизвестен · Самотесты · " + f.text
        if f.status not in ("skipped", "unsupported"):
            gap(message, True)
    frame = "Стоп-кадр " + (
        b.cause.text if b.cause.status == "ok" else "· " + b.cause.text
    )
    if b.cause.status != "ok":
        gap(frame)
    else:
        for q in obd.FROZEN:
            v = b.get(q)
            if v.status != "ok":
                gap("Стоп-кадр · " + LIVE.get("01" + q[2:4], q) + " · " + v.text)
    return Coverage(
        b.address, tuple(groups), tuple(readings), frame, lamp, tests, message
    )


def make(r, analysis=None):
    """Отсутствие необязательного запроса не является сбоем обмена."""
    gaps = []
    blocks = (
        tuple(_coverage(b, gaps) for b in r.result.blocks)
        if r.result and r.kind == "basic"
        else ()
    )
    gaps = [message for _, message in sorted(gaps, key=lambda x: x[0])]
    issues = r.result.issues if blocks else ()
    interrupted = r.status == "cancelled"
    failure = r.result.failure if r.result else ""
    if failure or r.status in ("error", "cancelled"):
        gaps.insert(0, STATES.get(failure or r.status, "Обмен прерван"))
    partial = bool(blocks) and (
        r.status != "ok"
        or any(b.read != 3 for b in blocks)
        or any(
            b.get("0101").status in ("broken", "missing", "timeout", "cancelled")
            for b in r.result.blocks
        )
    )
    connection = "vehicle" if blocks else "unconfirmed"
    limits = [LIMIT]
    if any(b.tests for b in blocks):
        limits.append(LAMP)
    if issues:
        limits.append(
            "По одному коду нельзя установить причину или выбрать деталь для замены."
        )
    if interrupted:
        title = "Проверка остановлена"
        detail = (
            "Показаны только полученные ответы."
            if blocks
            else "Нет сохранённых ответов для заключения."
        )
        step = "Проверьте, где остановилось чтение, прежде чем повторить проверку."
        action = "gaps" if blocks else "help"
    elif r.kind == "monitor":
        title = "Мониторинг датчиков"
        detail = (
            MONITOR
            if r.status in ("ok", "partial")
            else "Чтение датчиков прервано. Коды не запрашивались."
        )
        step = "Для чтения кодов нужна отдельная диагностика."
        action = "history"
    elif r.kind == "supported":
        title = "Список параметров"
        detail = "Коды неисправностей не запрашивались."
        step = "Для чтения кодов нужна отдельная диагностика."
        action = "history"
    elif not blocks:
        title = "Ответ автомобиля не подтверждён"
        detail = "Нет данных для заключения."
        step = "Сначала восстановите связь с автомобилем."
        action = "help"
    elif partial:
        title = "Получена часть данных"
        detail = "Автомобиль ответил, но некоторые данные получить не удалось."
        step = "Посмотрите, какие данные получить не удалось."
        action = "gaps"
    elif issues:
        title = "Обнаружены диагностические коды"
        detail = "Посмотрите описание кода и сохраните доступные условия его регистрации для специалиста."
        step = "Обсудите со специалистом, как проверить причину по коду и условиям регистрации."
        action = "shop"
    else:
        title = "В прочитанных группах кодов нет"
        detail = "Автомобиль ответил на диагностические запросы. В полученных ответах коды неисправностей не обнаружены."
        step = "Сохраните эту проверку. В дальнейшем с ней можно будет сравнить результаты повторной диагностики."
        action = (
            "first"
            if r.origin == "journal" and r.vehicle_id is None
            else "history"
            if r.origin in ("demo", "journal")
            else "short"
        )
        if action != "first":
            step = "Сравните с повторной диагностикой при похожих условиях. Эта запись не подтверждает исправность автомобиля."
    if blocks and not r.vehicle_id:
        step += (
            " При необходимости добавьте название автомобиля вручную."
            if r.origin == "journal"
            else ""
        )
    if (
        analysis
        and blocks
        and analysis.changes
        and analysis.title == review.GOALS["repair"]
    ):
        step = "Сравните результаты с проверкой до ремонта. " + step
    return Conclusion(
        r.source,
        r.session_id,
        r.date,
        r.vehicle_id,
        connection,
        partial,
        blocks,
        issues,
        tuple(gaps),
        tuple(limits),
        title,
        detail,
        step,
        action,
    )
