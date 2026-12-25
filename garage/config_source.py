"""Строгая проверка локальных копий настроек симулятора."""

from pathlib import Path

from . import PROFILES
from .config import (
    FORMAT,
    PARAMETERS,
    SOURCE,
    Comparison,
    Configuration,
    Settings,
    compare,
)
from .json_file import read_json

MAX_BYTES = 16 * 1024


def _check_fields(obj: object, required: set[str], section: str) -> None:
    if not isinstance(obj, dict):
        raise ValueError(f"{section} — ожидается объект JSON")
    unknown = obj.keys() - required
    missing = required - obj.keys()
    if unknown:
        raise ValueError(f"{section} — неизвестное поле {min(unknown)!r}")
    if missing:
        raise ValueError(f"{section} — отсутствует поле {min(missing)!r}")


def validate_config(doc: dict) -> Configuration:
    """Проверяет структуру и значения без приведения типов."""
    if isinstance(doc, dict) and ("frames" in doc or "schema_version" in doc):
        raise ValueError("запись поездки нельзя использовать как конфигурацию")
    _check_fields(doc, {"format", "source", "profile", "settings"}, "Конфигурация")
    if doc["format"] != FORMAT:
        raise ValueError(f"неверное поле format, поддерживается только {FORMAT}")
    if doc["source"] != SOURCE:
        raise ValueError(f"в поле source допустим только {SOURCE}")
    if not isinstance(doc["profile"], str) or doc["profile"] not in PROFILES:
        raise ValueError("в поле profile допустимы только logan и kalina")

    values = doc["settings"]
    _check_fields(values, {p.key for p in PARAMETERS}, "Настройки")
    for parameter in PARAMETERS:
        value = values[parameter.key]
        label = f"{parameter.label} ({parameter.key})"
        if parameter.choices is None:
            if type(value) is not bool:
                raise ValueError(f"{label} — нужно логическое значение true или false")
        elif type(value) is not int or value not in parameter.choices:
            allowed = ", ".join(map(str, parameter.choices))
            raise ValueError(f"{label} — допустимы только целые числа {allowed}")

    return Configuration(
        doc["format"], doc["source"], doc["profile"], Settings(**values)
    )


def load_config(path: str | Path) -> Configuration:
    path = Path(path)
    try:
        return validate_config(read_json(path, max_bytes=MAX_BYTES))
    except ValueError as exc:
        raise ValueError(f"{path.name!r} — {exc}") from exc
    except OSError as exc:
        raise ValueError(f"не удалось прочитать файл {path.name!r}") from exc


def compare_files(before: str | Path, after: str | Path) -> Comparison:
    """Проверяет обе копии до сравнения, включая случай двух ошибок."""
    configs = []
    errors = []
    for label, path in (("Исходная копия", before), ("Новая копия", after)):
        try:
            configs.append(load_config(path))
        except ValueError as exc:
            errors.append(f"{label} {exc}")
    if errors:
        raise ValueError("\n".join(errors))
    return compare(*configs)
