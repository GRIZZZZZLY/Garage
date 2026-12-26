"""Русское представление только проверенных показаний."""

from . import PROFILES, __version__
from .decoder import Reading
from .source import Frame, Recording

SCENES = {
    "ok": "Без ошибок",
    "pending": "Ожидающий код",
    "stored": "Сохранённый код",
    "nodata": "Нет данных о кодах",
    "timeout": "Обрыв связи",
    "broken": "Неполный ответ",
    "unsupported": "Температура недоступна",
}
NAMES = {
    "010C": "Обороты двигателя",
    "0105": "Температура ОЖ",
    "010D": "Скорость",
    "03": "Сохранённые коды",
    "07": "Ожидающие коды",
    "0A": "Постоянные коды",
}
UNITS = {"010C": "об/мин", "0105": "°C", "010D": "км/ч"}
FAILURES = {
    "nodata": "Нет данных",
    "timeout": "Обрыв связи",
    "broken": "Ошибка формата",
    "unsupported": "Не поддерживается",
}


def _result(row: Reading) -> str:
    if row.status != "ok":
        return FAILURES[row.status]
    if isinstance(row.value, tuple):
        return ", ".join(row.value) or "Кодов нет"
    number = str(row.value).removesuffix(".0").replace(".", ",")
    return f"{number} {UNITS[row.q]}"


def header(recording: Recording, mode: str) -> list[str]:
    training = " · Учебные данные" if recording.is_training else ""
    return [
        f"Garage Lab {__version__} · {mode}{training}",
        f"{PROFILES[recording.profile]} ({recording.profile}) · Источник {recording.source}"
        f" · Блок {recording.ecu}",
    ]


def frame_lines(recording: Recording, frame: Frame) -> list[str]:
    minutes, rest = divmod(frame.seconds, 60)
    lines = [
        f"Сценарий «{SCENES[recording.scenario]}» ({recording.scenario})"
        f" · {frame.seconds} с ({minutes:02}:{rest:02})",
    ]
    if not frame.readings:
        return lines
    lines.extend(
        ["", f"{'Запрос':8}{'Показатель':21}{'Результат':21}{'Статус':14}Ответ"]
    )
    for row in frame.readings:
        raw = "—" if row.raw is None else row.raw
        if row.status == "broken":
            raw = ascii(raw)
        lines.append(
            f"{row.q:8}{NAMES[row.q]:21}{_result(row):20} {row.status:14}{raw}"
        )
    return lines


def render(recording: Recording, seconds: int | None = None) -> str:
    return "\n".join(
        header(recording, "Replay") + frame_lines(recording, recording.at(seconds))
    )
