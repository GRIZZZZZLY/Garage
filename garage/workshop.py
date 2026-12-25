"""Расчёты и представление учебных данных, общие для разделов приложения."""

import csv
import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from statistics import mean

from .config import FORMAT, SOURCE, Configuration, Settings
from .json_file import check_local
from .source import Recording

INITIAL = {
    "logan": Settings(80, 20, False, False, False),
    "kalina": Settings(60, 10, False, False, False),
}
WORK_TYPES = ("Замена масла", "Замена фильтра салона", "Осмотр автомобиля")


def initial(profile: str) -> Configuration:
    return Configuration(FORMAT, SOURCE, profile, INITIAL[profile])


def clock(seconds: int) -> str:
    return f"{seconds // 60:02}:{seconds % 60:02}"


def number(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:,.1f}".removesuffix(".0").replace(",", " ").replace(".", ",")


def setting(value: int | bool, unit: str = "") -> str:
    if type(value) is bool:
        return "Вкл" if value else "Выкл"
    return f"{value} {unit}".strip()


@dataclass(frozen=True)
class Summary:
    minimum: float | None
    average: float | None
    maximum: float | None
    count: int
    missing: int


def series(recording: Recording, metric: int) -> tuple:
    return tuple(frame.readings[metric].value for frame in recording.frames)


def summary(values: tuple) -> Summary:
    valid = [v for v in values if v is not None]
    return Summary(
        min(valid, default=None),
        mean(valid) if valid else None,
        max(valid, default=None),
        len(valid),
        len(values) - len(valid),
    )


def segments(values: tuple) -> list:
    """Каждый непрерывный участок графика рисуется отдельно."""
    parts = []
    for i, value in enumerate(values):
        if value is not None:
            if i == 0 or values[i - 1] is None:
                parts.append([])
            parts[-1].append((i, value))
    return parts


def instruments(recording: Recording, seconds: int, config: Settings) -> list[str]:
    items = []
    if config.trip:
        speeds = series(recording, 2)[: seconds // 10 + 1]
        distance = (
            None
            if None in speeds
            else sum((a + b) * 5 / 3600 for a, b in zip(speeds, speeds[1:]))
        )
        items.append(f"Путь  {number(distance)} км")
    if config.temp:
        temp = recording.at(seconds).readings[1].value
        items.append(f"Температура  {number(temp)} °C")
    if config.clock:
        items.append(f"В пути  {clock(seconds)}")
    return items


def modules(config: Configuration) -> list:
    s = config.settings
    prefix = "SIM-LG-" if config.profile == "logan" else "SIM-KL-"
    return [
        (
            "Двигатель",
            prefix + "ENG",
            "1.3",
            "Обороты, температура, скорость и коды двигателя. Настройки комфорта на них не влияют.",
        ),
        (
            "Кузовная электроника",
            prefix + "BCM",
            "2.1",
            f"Освещение салона после закрытия дверей — {s.delay} с",
        ),
        (
            "Панель приборов",
            prefix + "IPC",
            "1.5",
            f"Подсветка {s.light} %   ·   Бортовой компьютер — {setting(s.trip)}\n"
            f"Температура двигателя — {setting(s.temp)}   ·   Время в пути — {setting(s.clock)}",
        ),
    ]


@dataclass(frozen=True)
class Work:
    kind: str
    day: str
    km: int
    interval: int

    def __post_init__(self):
        try:
            day = date.fromisoformat(self.day)
        except (ValueError, TypeError):
            raise ValueError("Укажите дату в формате ГГГГ-ММ-ДД.") from None
        if day.isoformat() != self.day or not 1900 <= day.year <= 2099:
            raise ValueError("Нужна дата с 1900 по 2099 год в формате ГГГГ-ММ-ДД.")
        if self.kind not in WORK_TYPES:
            raise ValueError("Выберите вид работы.")
        if type(self.km) is not int or not 0 <= self.km <= 9_999_999:
            raise ValueError("Укажите пробег от 0 до 9 999 999 км.")
        if type(self.interval) is not int or not 1 <= self.interval <= 999_999:
            raise ValueError("Укажите интервал от 1 до 999 999 км.")

    @property
    def next_km(self):
        return self.km + self.interval


def save_json(path: Path, data: dict) -> None:
    check_local(path)
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    with path.open("x", encoding="utf-8") as file:
        file.write(text + "\n")


def export_trip(
    path: Path, record: Recording, seconds: int, freeze: dict | None
) -> None:
    record.at(seconds)
    doc = dict(
        schema_version=record.schema_version,
        source=record.source,
        profile=record.profile,
        scenario=record.scenario,
        ecu=record.ecu,
        selected_s=seconds,
        freeze=freeze,
        frames=[asdict(frame) for frame in record.frames],
    )
    save_json(path, doc)


def export_csv(path: Path, record: Recording) -> None:
    check_local(path)
    with path.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "source",
                "profile",
                "scenario",
                "time_s",
                "request",
                "response",
                "status",
                "value",
                "unit",
            ]
        )
        for frame in record.frames:
            for i, row in enumerate(frame.readings):
                value = (
                    " ".join(row.value) if isinstance(row.value, tuple) else row.value
                )
                raw = row.raw or ""
                if raw.lstrip().startswith(("=", "+", "-", "@")):
                    raw = "'" + raw
                writer.writerow(
                    [
                        record.source,
                        record.profile,
                        record.scenario,
                        frame.seconds,
                        row.q,
                        raw,
                        row.status,
                        value,
                        ("rpm", "C", "km/h", "", "", "")[i],
                    ]
                )
