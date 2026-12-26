"""Проверка локальной установки. Не запускает опрос и не открывает базу владельца."""

import sys
from contextlib import closing

from . import PROFILES, __version__
from .config_source import load_config
from .source import SCENARIOS


def _check_tk(root):
    try:
        import tkinter as tk
    except ImportError:
        return False, "Установите Python с поддержкой Tcl/Tk и Tkinter."

    own = root is None
    try:
        if own:
            root = tk.Tk()
            root.withdraw()
        tcl = root.tk.call("info", "patchlevel")
        version = root.tk.call("package", "require", "Tk")
        return True, f"Tcl {tcl} · Tk {version} · рабочее окно доступно"
    except tk.TclError:
        return (
            False,
            "Не удалось открыть окно Tk. Проверьте установку Tcl/Tk и рабочий стол.",
        )
    finally:
        if own and root is not None:
            root.destroy()


def _examples(folder):
    from .library import read_trip

    trips = copies = 0
    failed = []
    for profile in PROFILES:
        for scene in SCENARIOS:
            path = folder / "examples" / f"{profile}-{scene}.json"
            try:
                rec = read_trip(path).record
                if (rec.profile, rec.scenario) != (profile, scene):
                    raise ValueError
            except (OSError, ValueError):
                failed.append(path.name)
            else:
                trips += 1
        for kind in ("initial", "enabled"):
            path = folder / "config-examples" / f"{profile}-{kind}.json"
            try:
                if load_config(path).profile != profile:
                    raise ValueError
            except (OSError, ValueError):
                failed.append(path.name)
            else:
                copies += 1
    return trips, copies, failed


def check_computer(root=None) -> tuple[bool, str]:
    """При запуске из приложения используем уже открытое окно Tk."""
    python_ok = sys.version_info >= (3, 11)
    lines = [
        f"Garage Lab {__version__} · Проверка ПК",
        "",
        f"Python {sys.version.split()[0]}"
        + ("" if python_ok else " · требуется 3.11 или новее"),
    ]
    tk_ok, message = _check_tk(root)
    lines.append(message)
    ready = python_ok and tk_ok
    try:
        import sqlite3
    except ImportError:
        ready = False
        lines.append(
            "SQLite недоступна. Установите Python с SQLite и повторите проверку."
        )
    else:
        from .library import ROOT, SCHEMA

        try:
            with closing(sqlite3.connect(":memory:")) as db:
                db.executescript(SCHEMA)
                db.execute("SELECT id FROM trips LIMIT 1").fetchone()
            lines.append(
                f"SQLite {sqlite3.sqlite_version} · схема Garage Lab проверена в памяти"
            )
        except sqlite3.Error:
            ready = False
            lines.append("Не удалось создать учебную базу в памяти. Проверьте SQLite.")
        trips, copies, failed = _examples(ROOT)
        lines.append(f"Проверено учебных поездок — {trips}, копий настроек — {copies}.")
        if failed:
            ready = False
            lines.append(
                "Восстановите отсутствующие или повреждённые примеры из поставки Garage Lab."
            )
            lines.extend(f"  {file}" for file in failed)

    lines.extend(
        [
            "",
            "Можно запускать учебное приложение."
            if ready
            else "Проверка не пройдена. Повторите её после исправлений.",
            "",
            "USB ELM327 отключён при проверке ПК. Порты не запрашивались.",
            "Драйвер, адаптер и совместимость с автомобилем не проверялись.",
        ]
    )
    return ready, "\n".join(lines)
