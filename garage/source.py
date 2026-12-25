"""Чтение локального экспорта Garage 0.1 и сверка всех его ответов."""

from dataclasses import dataclass
from pathlib import Path

from . import PROFILES
from .decoder import REQUESTS, Reading, decode
from .json_file import read_json

SCENARIOS = ("ok", "pending", "stored", "nodata", "timeout", "broken", "unsupported")
TIMES = range(0, 601, 10)


def check_time(seconds: int, field: str) -> None:
    if type(seconds) is not int or seconds not in TIMES:
        raise ValueError(f"для {field} нужна отметка от 0 до 600 секунд с шагом 10")


@dataclass(frozen=True)
class Frame:
    seconds: int
    readings: tuple[Reading, ...]


@dataclass(frozen=True)
class Recording:
    path: Path
    schema_version: int
    source: str
    profile: str
    scenario: str
    ecu: str
    selected_s: int
    frames: tuple[Frame, ...]

    @property
    def history_key(self) -> tuple[str, str]:
        """Учебная история каждого профиля отделена от других источников."""
        return self.source, self.profile

    @property
    def is_training(self) -> bool:
        return self.source == "simulator"

    def at(self, seconds: int | None = None) -> Frame:
        if seconds is None:
            seconds = self.selected_s
        check_time(seconds, "--at")
        return self.frames[TIMES.index(seconds)]


def _checked_reading(item: dict) -> Reading:
    if not isinstance(item, dict) or not item.keys() >= {"q", "raw", "status", "value"}:
        raise ValueError("для каждого ответа нужны поля q, raw, status и value")
    q = item["q"]
    result = decode(q, item["raw"], null_status=item["status"])
    if result.status != item["status"]:
        raise ValueError(
            f"запрос {q}, по raw получен статус {result.status}, "
            f"в записи status={item['status']!r}"
        )
    actual = list(result.value) if isinstance(result.value, tuple) else result.value
    # В Python False == 0 и True == 1, но в JSON это разные типы.
    if isinstance(item["value"], bool) or actual != item["value"]:
        raise ValueError(
            f"запрос {q}, по raw получено {actual!r}, в записи value={item['value']!r}"
        )
    return result


def _read_frame(frame: dict, seconds: int) -> Frame:
    if (
        not isinstance(frame, dict)
        or type(frame.get("seconds")) is not int
        or frame["seconds"] != seconds
    ):
        raise ValueError(f"нарушен порядок отметок, ожидалось {seconds} с")
    rows = frame.get("readings")
    if not isinstance(rows, list) or len(rows) != len(REQUESTS):
        raise ValueError("в readings должно быть шесть разных запросов")
    by_request = {}
    for row in rows:
        result = _checked_reading(row)
        if result.q in by_request:
            raise ValueError(f"повтор запроса {result.q}")
        by_request[result.q] = result
    return Frame(seconds, tuple(by_request[q] for q in REQUESTS))


def load_recording(path: str | Path) -> Recording:
    """Возвращает только целиком проверенную запись, независимо от выбранной секунды."""
    path = Path(path)
    return parse_recording(read_json(path), path)


def parse_recording(doc: dict, path: Path) -> Recording:
    """Общая проверка экспорта из файла и сохранённой копии в SQLite."""
    if "settings" in doc or doc.get("format") == "garage.config.v1":
        raise ValueError("это конфигурация, для replay нужна запись поездки")
    if type(doc.get("schema_version")) is not int or doc["schema_version"] != 1:
        raise ValueError("поддерживается только schema_version=1")
    for field, allowed in (
        ("source", ("simulator",)),
        ("profile", tuple(PROFILES)),
        ("scenario", SCENARIOS),
        ("ecu", ("test-engine",)),
    ):
        if doc.get(field) not in allowed:
            raise ValueError(f"для поля {field} допустимо только {', '.join(allowed)}")
    check_time(doc.get("selected_s"), "selected_s")
    frames = doc.get("frames")
    if not isinstance(frames, list) or len(frames) != len(TIMES):
        raise ValueError("в frames нужна 61 отметка от 0 до 600 с")
    checked = []
    for seconds, frame in zip(TIMES, frames):
        try:
            checked.append(_read_frame(frame, seconds))
        except ValueError as exc:
            raise ValueError(f"отметка {seconds} с — {exc}") from exc
    return Recording(
        path,
        doc["schema_version"],
        doc["source"],
        doc["profile"],
        doc["scenario"],
        doc["ecu"],
        doc["selected_s"],
        tuple(checked),
    )
