"""Проверка из журнала и учебные показания обзора."""

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
import math

from garage import PROFILES
from garage.engine_log import all_sessions, session_name
from garage.results import number
from .demo_data import fixture, measurements

METRICS = (
    ("Обороты", "об/мин", "rpm"),
    ("Температура ОЖ", "°C", "temp"),
    ("Скорость", "км/ч", "speed"),
    ("Напряжение ЭБУ", "В", "battery"),
    ("Кратк. коррекция", "%", "fuel"),
    ("Длит. коррекция", "%", "fuel"),
    ("Нагрузка", "%", "pulse"),
    ("Воздух на впуске", "°C", "temp"),
)


@dataclass(frozen=True)
class Snapshot:
    profile: str | None
    session: int
    stamp: str
    state: str
    source: str = "usb"
    name: str = ""


def latest():
    rows = all_sessions(latest=True)
    if not rows:
        return None
    row = rows[0]
    status = {
        "ok": "Чтение завершено",
        "partial": "Частичные данные",
        "error": "Ошибка чтения",
        "interrupted": "Чтение прервано",
        "cancelled": "Чтение отменено",
    }
    try:
        stamp = datetime.fromisoformat(row["started"]).strftime("%d.%m.%Y · %H:%M")
    except (TypeError, ValueError):
        stamp = "Дата неизвестна"
    return Snapshot(
        row["profile"],
        row["id"],
        stamp,
        status.get(row["status"], "Снимок"),
        name=session_name(row),
    )


@dataclass(frozen=True)
class Demo:
    profile: str
    session: str
    suffix: str
    km: int | None
    protocol: str
    stamp: str
    readings: tuple
    issues: tuple
    changes: tuple
    due: int
    date: str
    days: int
    source: str = "fixture"
    kind: str = "log"
    binding: str = "vin"
    title: str = ""
    vehicle_id: str | None = None
    started: str = ""
    memo: str = ""

    @property
    def partial(self):
        return self.kind == "partial"

    @property
    def linked(self):
        return self.binding in ("vin", "manual")

    @property
    def service(self):
        return (
            self.binding == "vin" and self.profile in PROFILES and self.km is not None
        )

    @property
    def identity(self):
        if self.binding == "vin":
            return f"VIN •••• {self.suffix}"
        return {
            "manual": "Ручная привязка",
            "private": "Без запоминания",
            "fresh": "Новый VIN •••• 6712",
            "conflict": "VIN расходятся",
            "missing": "VIN недоступен",
            "none": "Без привязки",
        }[self.binding]

    @property
    def warning(self):
        return {
            "none": "Привязка снята. Вы можете выбрать другую машину.",
            "private": "Сеанс не связан с машиной по вашему выбору.",
            "fresh": "Присвойте имя новой машине, чтобы узнавать её в следующий раз.",
            "conflict": "Блоки сообщили разные VIN. Проверка сохранена отдельно.",
            "missing": "Машина не передала VIN. Проверка сохранена отдельно.",
        }.get(self.binding, "")

    @property
    def name(self):
        return self.title or PROFILES.get(
            self.profile,
            "Новый автомобиль"
            if self.binding == "fresh"
            else "Автомобиль без привязки",
        )

    @property
    def plan(self):
        return f"План · {number(self.due)} км или {self.date}"

    @property
    def remaining(self):
        return f"Осталось {number(self.due - self.km)} км или {self.days} дн."

    def sample(self, t, index):
        """Только синтетическая кривая dataAt из прототипа. Точка 05:00 задана снимком."""
        if self.partial and 300 <= t <= 313:
            return None
        end = measurements(self.kind)[index]
        if end is None:
            return None
        mix = min(1, abs(t - 300) / 32)
        u = math.sin(t / 16) + 0.28 * math.cos(t / 4) + 0.09 * math.sin(t * 0.8)
        speed = max(
            0, 39 + 30 * math.sin(t / 17) + 9 * math.cos(t / 8) + 3 * math.sin(t / 4)
        )
        pulse = math.exp(-((t - 324) ** 2) / 20) if self.issues else 0
        value = (
            max(
                740,
                900 + speed * 24 + 110 * math.cos(t / 3) + pulse * 525 * math.sin(t),
            ),
            min(96, self.readings[1] + (t - 300) * 0.039 + 2 * u),
            speed,
            14 + 0.20 * u - 0.27 * pulse,
            end + 1.2 * u,
            end + 0.3 * u,
            20 + speed / 2 + 2 * u,
            end + 1.7 * u,
        )[index]
        return round(end * (1 - mix) + value * mix, 2 if index in (3, 4, 5) else 0)


@lru_cache(maxsize=2)
def scenario(profile):
    if profile == "kalina":
        return Demo(
            profile,
            "ok",
            "1526",
            112430,
            "K-Line",
            "25 дек. 2026 · 19:00",
            measurements("ok")[:4],
            fixture("ok").issues,
            ("Коды в доступных группах не изменились.",),
            118000,
            "15 сент. 2027",
            264,
            kind="ok",
        )
    if profile != "logan":
        raise ValueError("Неизвестный сценарий")
    return Demo(
        profile,
        "log",
        "4821",
        84620,
        "CAN",
        "25 дек. 2026 · 10:42",
        measurements("log")[:4],
        fixture("log").issues,
        (
            "P0301 теперь в группе «Сохранённые».",
            "P0133 появился после прошлой проверки.",
        ),
        85400,
        "16 мар. 2027",
        81,
    )
