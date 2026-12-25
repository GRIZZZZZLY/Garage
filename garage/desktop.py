"""Вход в настольное приложение. Для терминальных команд Qt не импортируется."""

import sys
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path


def load_runtime():
    root = Path(__file__).resolve().parents[1]
    local = root / ".qt-runtime" / f"py{sys.version_info.major}{sys.version_info.minor}"
    if local.is_dir() and str(local) not in sys.path:
        sys.path.insert(0, str(local))
    return all(
        find_spec(name) is not None for name in ("PySide6", "pyqtgraph", "numpy")
    )


def run(path, *, inspections=False, classic=False):
    # Не смешиваем два графических цикла в процессе уже открытого приложения Tk.
    embedded = getattr(sys.modules.get("tkinter"), "_default_root", None) is not None
    if classic or embedded or not load_runtime():
        from .app import run as legacy

        return legacy(path, inspections=inspections)
    return import_module("garage_qt.main").run(path, inspections=inspections)
