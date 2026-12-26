"""Представление проверенных конфигураций в терминале."""

from . import PROFILES, __version__
from .config import PARAMETERS, SOURCE, Comparison, Configuration


def _header(title: str, data: Configuration | Comparison) -> list[str]:
    source = "Симулятор" if data.source == SOURCE else data.source
    return [
        f"Garage Lab {__version__} · {title}",
        "",
        f"Автомобиль — {PROFILES[data.profile]}",
        f"Источник — {source}",
    ]


def render_validation(config: Configuration) -> str:
    lines = _header("Проверка конфигурации", config)
    lines.extend(
        [
            f"Формат — {config.format}",
            f"Проверено параметров — {len(PARAMETERS)}",
            "",
            "Конфигурация корректна.",
        ]
    )
    return "\n".join(lines)


def _value(value: int | bool, unit: str) -> str:
    if isinstance(value, bool):
        return "Вкл" if value else "Выкл"
    return f"{value} {unit}"


def render_diff(result: Comparison) -> str:
    lines = _header("Сравнение конфигураций", result)
    lines.extend([f"Обнаружено изменений — {len(result.changes)}", ""])
    if not result.changes:
        lines.append("Изменений нет.")
    for change in result.changes:
        parameter = change.parameter
        old = _value(change.before, parameter.unit)
        new = _value(change.after, parameter.unit)
        lines.append(f"{parameter.label:25}{old} → {new}")
    lines.extend(["", "Изменения не применены."])
    return "\n".join(lines)
