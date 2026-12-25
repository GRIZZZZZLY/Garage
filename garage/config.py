"""Учебные конфигурации и их сравнение без доступа к файлам или устройствам."""

from dataclasses import dataclass

FORMAT = "garage.config.v1"
SOURCE = "simulator"


@dataclass(frozen=True)
class Parameter:
    key: str
    label: str
    choices: tuple[int, ...] | None = None  # У переключателей только true и false.
    unit: str = ""


PARAMETERS = (
    Parameter("light", "Подсветка приборов", (40, 60, 80, 100), "%"),
    Parameter("delay", "Освещение салона", (0, 10, 20, 30, 45), "с"),
    Parameter("trip", "Бортовой компьютер"),
    Parameter("temp", "Температура двигателя"),
    Parameter("clock", "Время в пути"),
)


@dataclass(frozen=True)
class Settings:
    light: int
    delay: int
    trip: bool
    temp: bool
    clock: bool


@dataclass(frozen=True)
class Configuration:
    format: str
    source: str
    profile: str
    settings: Settings


@dataclass(frozen=True)
class Change:
    parameter: Parameter
    before: int | bool
    after: int | bool


@dataclass(frozen=True)
class Comparison:
    profile: str
    source: str
    changes: tuple[Change, ...]


def compare(before: Configuration, after: Configuration) -> Comparison:
    """Сравнивает две проверенные копии в порядке справочника параметров."""
    if before.profile != after.profile:
        raise ValueError("нельзя сравнивать конфигурации разных автомобилей")
    if before.format != after.format or before.source != after.source:
        raise ValueError("у конфигураций разные форматы или источники")

    changes = []
    for parameter in PARAMETERS:
        old = getattr(before.settings, parameter.key)
        new = getattr(after.settings, parameter.key)
        if old != new:
            changes.append(Change(parameter, old, new))
    return Comparison(before.profile, before.source, tuple(changes))
