"""Перенос только журнала проверок. Учебная база открывается другим модулем."""

from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import tempfile
from time import monotonic

from . import PROFILES
from .json_file import check_local
from .usb import UsbError

APP_ID = 0x474F4244
VERSION = 2
BASE = "id profile source started version protocol status details summary".split()
EXTRA = "vehicle_id binding transport km memo".split()
OLD = {
    "vehicles": "profile fields",
    "inspections": "session_id profile evidence exported",
}
NEW = {
    "vehicle_cards": "vehicle_id name km year engine legacy_profile",
    "binding_log": "change_id session_id changed old_vehicle new_vehicle old_binding new_binding",
}
SESSION = """CREATE TABLE sessions_new(
    id INTEGER PRIMARY KEY,
    profile TEXT,
    source TEXT NOT NULL CHECK(source='usb'),
    started TEXT NOT NULL, version TEXT NOT NULL, protocol TEXT,
    status TEXT NOT NULL, details TEXT NOT NULL, summary TEXT NOT NULL,
    vehicle_id INTEGER REFERENCES vehicle_cards(vehicle_id),
    binding TEXT NOT NULL DEFAULT 'none' CHECK(binding IN ('legacy','none','manual')),
    transport TEXT NOT NULL DEFAULT 'usb',
    km INTEGER CHECK(km BETWEEN 0 AND 9999999),
    memo TEXT NOT NULL DEFAULT '' CHECK(length(memo)<=800),
    CHECK((binding='manual')=(vehicle_id IS NOT NULL))
)"""


def schema(db, *, fresh=False):
    marker = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    tables = {
        r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    if fresh and not marker and not version and not tables:
        return 0
    if marker != APP_ID or version not in (1, VERSION):
        raise UsbError("Файл журнала USB имеет другой формат или неизвестную версию.")
    for name, fields in {
        "sessions": BASE + (EXTRA if version == VERSION else []),
        **{k: v.split() for k, v in OLD.items() if version == VERSION or k in tables},
        **({k: v.split() for k, v in NEW.items()} if version == VERSION else {}),
    }.items():
        columns = [r[1] for r in db.execute(f"PRAGMA table_info({name})")]
        if columns != fields:
            raise UsbError(
                "Состав таблиц журнала не соответствует его версии. Файл сохранён без изменений."
            )
    if version == 1 and (set(NEW) & tables or "sessions_new" in tables):
        raise UsbError("Обнаружена незавершённая схема журнала.")
    return version


def verify(db, expected):
    if (
        schema(db) != expected
        or [r[0] for r in db.execute("PRAGMA integrity_check")] != ["ok"]
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise UsbError("Проверка целостности журнала не пройдена.")
    db.execute("SELECT id,details FROM sessions LIMIT 1").fetchone()


def copy_database(db, target, version):
    """backup включает незаписанные в основной файл страницы WAL. Цель всегда новая."""
    import sqlite3

    deadline = monotonic() + 10

    def progress(status, left, total):
        if (
            status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
            and monotonic() > deadline
        ):
            raise UsbError("Журнал занят. Повторите после закрытия других окон.")

    with closing(sqlite3.connect(target)) as dst:
        db.backup(dst, pages=128, progress=progress, sleep=0.05)
    with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as check:
        verify(check, version)


def recover(backup, output):
    """Восстановление рядом с оригиналом, только в несуществующий файл."""
    import sqlite3

    try:
        for path in (backup, output):
            check_local(Path(path))
        backup, output = Path(backup).absolute(), Path(output).absolute()
        if any(
            Path(str(output) + end).exists() for end in ("-wal", "-shm", "-journal")
        ):
            raise UsbError(
                "Рядом с выбранным файлом есть служебные файлы SQLite. Укажите другое имя."
            )
        with closing(
            sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True, timeout=2)
        ) as source:
            version = schema(source)
            verify(source, version)
            with output.open("xb"):
                pass
            copy_database(source, output, version)
    except (OSError, ValueError, sqlite3.Error):
        raise UsbError(
            "Не удалось восстановить копию. Выберите новый локальный файл и проверьте исходную базу."
        ) from None


def legacy_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS vehicles(
        profile TEXT PRIMARY KEY, fields TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS inspections(
        session_id INTEGER PRIMARY KEY REFERENCES sessions(id),
        profile TEXT NOT NULL, evidence TEXT NOT NULL,
        exported INTEGER NOT NULL DEFAULT 0)""")


def _convert(db, version):
    db.execute("""CREATE TABLE vehicle_cards(
        vehicle_id INTEGER PRIMARY KEY, name TEXT NOT NULL,
        km INTEGER CHECK(km BETWEEN 0 AND 9999999), year TEXT NOT NULL,
        engine TEXT NOT NULL, legacy_profile TEXT UNIQUE)""")
    db.execute(SESSION)
    if version:
        db.execute("""INSERT INTO sessions_new(id,profile,source,started,version,protocol,status,details,summary,binding)
            SELECT id,profile,source,started,version,protocol,status,details,summary,'legacy' FROM sessions""")
        db.execute("DROP TABLE sessions")
        # Детальные карточки 1.1 остаются целиком в vehicles. Имя не доказывает связь с сеансами.
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='vehicles'"
        ).fetchone():
            for profile, raw in db.execute("SELECT profile,fields FROM vehicles"):
                try:
                    fields = json.loads(raw)
                    if profile not in PROFILES or not isinstance(fields, dict):
                        raise ValueError
                    db.execute(
                        "INSERT INTO vehicle_cards(name,year,engine,legacy_profile) VALUES(?,?,?,?)",
                        (
                            PROFILES[profile],
                            fields.get("year", ""),
                            fields.get("engine", ""),
                            profile,
                        ),
                    )
                except (ValueError, TypeError, RecursionError):
                    raise UsbError("Карточка прежнего журнала повреждена.") from None
    db.execute("ALTER TABLE sessions_new RENAME TO sessions")
    legacy_tables(db)
    db.execute("""CREATE TABLE inspections_new(
        session_id INTEGER PRIMARY KEY REFERENCES sessions(id),
        profile TEXT, evidence TEXT NOT NULL, exported INTEGER NOT NULL DEFAULT 0)""")
    db.execute(
        "INSERT INTO inspections_new SELECT session_id,profile,evidence,exported FROM inspections"
    )
    db.execute("DROP TABLE inspections")
    db.execute("ALTER TABLE inspections_new RENAME TO inspections")
    db.execute("""CREATE TABLE binding_log(
        change_id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES sessions(id),
        changed TEXT NOT NULL, old_vehicle INTEGER REFERENCES vehicle_cards(vehicle_id),
        new_vehicle INTEGER REFERENCES vehicle_cards(vehicle_id),
        old_binding TEXT NOT NULL, new_binding TEXT NOT NULL)""")
    db.execute("CREATE INDEX sessions_vehicle ON sessions(vehicle_id, started)")
    db.execute(f"PRAGMA application_id={APP_ID}")
    db.execute(f"PRAGMA user_version={VERSION}")


def upgrade(db, path, version):
    if version == VERSION:
        return None
    backup = None
    revision = db.execute("PRAGMA data_version").fetchone()[0]
    if version:
        verify(db, version)
        stem = path.stem + datetime.now().strftime("-before-v2-%Y%m%d-%H%M%S-")
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=stem, suffix=".sqlite3", delete=False
        ) as file:
            backup = Path(file.name)
        copy_database(db, backup, version)
    # Внешние ключи старой inspections ссылаются на sessions. Заменяем
    # таблицу целиком, не переименовывая исходную и не меняя эти ссылки.
    db.execute("PRAGMA foreign_keys=OFF")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if (
                db.execute("PRAGMA data_version").fetchone()[0] != revision
                or schema(db, fresh=not version) != version
            ):
                raise UsbError(
                    "Пока создавалась копия, журнал изменился. Повторите перенос."
                )
            _convert(db, version)
            verify(db, VERSION)
    finally:
        db.execute("PRAGMA foreign_keys=ON")
    return backup
