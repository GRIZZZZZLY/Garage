"""Журнал USB отдельно от базы учебных поездок и её резервных копий."""

import json
from contextlib import closing, contextmanager

from . import PROFILES
from .paths import DATA
from .usb import UsbError

DATABASE = DATA / "engine.sqlite3"
_APP_ID = 0x474F4244


def _check(db, *, create):
    marker = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if (marker, version) == (_APP_ID, 1):
        return
    if (
        not create
        or marker
        or version
        or db.execute("SELECT 1 FROM sqlite_master").fetchone()
    ):
        raise UsbError("Файл журнала USB имеет другой формат.")
    db.executescript(f"""
        BEGIN IMMEDIATE;
        PRAGMA application_id={_APP_ID};
        PRAGMA user_version=1;
        CREATE TABLE sessions(
            id INTEGER PRIMARY KEY,
            profile TEXT NOT NULL CHECK(profile IN ('logan','kalina')),
            source TEXT NOT NULL CHECK(source='usb'),
            started TEXT NOT NULL,
            version TEXT NOT NULL,
            protocol TEXT,
            status TEXT NOT NULL,
            details TEXT NOT NULL,
            summary TEXT NOT NULL
        );
        COMMIT;
    """)


@contextmanager
def journal(session):
    """Резервируем запись перед открытием порта, без транзакции на время обмена."""
    try:
        import sqlite3
    except ImportError:
        raise UsbError("Для журнала USB нужен Python с SQLite.") from None
    reserved = False
    try:
        DATABASE.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(DATABASE, timeout=2)) as db:
            _check(db, create=True)
            with db:
                row = db.execute(
                    """INSERT INTO sessions(profile,source,started,version,status,details,summary)
                       VALUES(?,'usb',?,?,'interrupted','{}',?)""",
                    (
                        session.profile,
                        session.started,
                        session.version,
                        "Сеанс прерван до сохранения результата. Состояние неизвестно.",
                    ),
                ).lastrowid
            reserved = True
            try:
                yield
            finally:
                with db:
                    db.execute(
                        "UPDATE sessions SET protocol=?,status=?,details=?,summary=? WHERE id=?",
                        (
                            session.protocol,
                            session.status,
                            json.dumps(session.details(), ensure_ascii=False),
                            session.summary(),
                            row,
                        ),
                    )
    except (OSError, sqlite3.Error):
        if reserved:
            raise UsbError(
                "Не удалось сохранить итог проверки USB. Проверьте журнал и состояние порта."
            ) from None
        raise UsbError("Журнал USB недоступен. Порт не открывался.") from None


def check_profile(profile):
    if profile not in PROFILES:
        raise UsbError("Выберите автомобиль.")


@contextmanager
def open_log(*, write=False):
    """При просмотре не создаём базу или таблицы, в том числе у пользователей 0.8."""
    if not write and not DATABASE.is_file():
        yield None
        return
    try:
        import sqlite3
    except ImportError:
        raise UsbError("Для журнала USB нужен Python с SQLite.") from None
    try:
        if write:
            DATABASE.parent.mkdir(parents=True, exist_ok=True)
        mode = "rwc" if write else "ro"
        with closing(
            sqlite3.connect(DATABASE.as_uri() + "?mode=" + mode, uri=True, timeout=2)
        ) as db:
            _check(db, create=write)
            db.row_factory = sqlite3.Row
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("""CREATE TABLE IF NOT EXISTS vehicles(
                        profile TEXT PRIMARY KEY, fields TEXT NOT NULL)""")
                    db.execute("""CREATE TABLE IF NOT EXISTS inspections(
                        session_id INTEGER PRIMARY KEY REFERENCES sessions(id),
                        profile TEXT NOT NULL, evidence TEXT NOT NULL,
                        exported INTEGER NOT NULL DEFAULT 0)""")
                yield db
    except (OSError, sqlite3.Error):
        raise UsbError(
            "Журнал USB недоступен. Проверьте файл и права доступа."
        ) from None


def session_rows(profile):
    check_profile(profile)
    with open_log() as db:
        if db is None:
            return []
        return db.execute(
            """SELECT * FROM sessions WHERE profile=? AND source='usb'
               ORDER BY id DESC""",
            (profile,),
        ).fetchall()


def session_row(profile, number=None):
    check_profile(profile)
    with open_log() as db:
        if db is None:
            return None
        return db.execute(
            """SELECT * FROM sessions WHERE profile=? AND source='usb'
               AND (? IS NULL OR id=?) ORDER BY id DESC LIMIT 1""",
            (profile, number, number),
        ).fetchone()


def last_row(profile: str):
    return session_row(profile)


def last_session(profile: str) -> str:
    row = last_row(profile)
    if row is None:
        return "В журнале USB пока нет сеансов этой машины."
    return "Из журнала USB · " + PROFILES[profile] + "\n" + row["summary"]
