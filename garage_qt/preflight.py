"""Проверка локальных компонентов без импорта драйвера и без портов."""

from contextlib import closing
from importlib.metadata import PackageNotFoundError, version
import sqlite3
import sys
import PySide6
import pyqtgraph
from garage.library import ROOT, SCHEMA
from garage.inspection_text import SAMPLES
from garage.preflight import _examples
from garage.usb_report import replay
from garage.usb import UsbError
from .design import details


def summary():
    try:
        serial = version("pyserial")
    except PackageNotFoundError:
        serial = "не найден"
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(SCHEMA)
    trips, configs, failed = _examples(ROOT)
    for profile, file in SAMPLES.items():
        try:
            replay(ROOT / "qa" / file, profile=profile, example=True)
        except UsbError:
            failed.append(file)
    return "\n".join(
        [
            f"Python {sys.version.split()[0]}   ·   PySide6 {PySide6.__version__}   ·   PyQtGraph {pyqtgraph.__version__}",
            f"SQLite {sqlite3.sqlite_version}   ·   учебных поездок {trips}, копий настроек {configs}",
            "Проверьте файлы — " + ", ".join(failed)
            if failed
            else "Примеры Logan и Kalina проверены.",
            "",
            f"pySerial — {serial}. Для USB нужна версия 3.5.",
            "Порты не запрашивались. Адаптер и автомобили не проверялись.",
        ]
    )


def check_pc(parent):
    parent.pause()
    details(parent, "Проверка ПК", summary())
