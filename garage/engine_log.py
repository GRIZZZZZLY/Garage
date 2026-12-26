"""Журнал USB отдельно от базы учебных поездок и её резервных копий."""

import json
from contextlib import closing, contextmanager

from . import PROFILES
from .paths import DATA
from . import log_schema
from .usb import UsbError

DATABASE = DATA / "engine.sqlite3"
_APP_ID = log_schema.APP_ID


def _check(db, *, fresh, modern):
    version = log_schema.schema(db, fresh=fresh)
    if modern:
        return log_schema.upgrade(db, DATABASE, version)
    if version:
        return None
    # Для прежнего режима 1.1 сохраняем совместимый формат до явной
    # записи карточки/заметки в новую историю либо переноса через CLI.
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
        fresh = not DATABASE.exists()
        with closing(sqlite3.connect(DATABASE, timeout=2)) as db:
            _check(db, fresh=fresh, modern=session.profile is None)
            version = log_schema.schema(db)
            db.execute("PRAGMA foreign_keys=ON")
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
                if version == log_schema.VERSION and session.profile is not None:
                    db.execute(
                        "UPDATE sessions SET binding='legacy' WHERE id=?", (row,)
                    )
            session.session_id = row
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
def open_log(*, write=False, modern=False):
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
        fresh = write and not DATABASE.exists()
        mode = "rwc" if write else "ro"
        with closing(
            sqlite3.connect(DATABASE.as_uri() + "?mode=" + mode, uri=True, timeout=2)
        ) as db:
            _check(db, fresh=fresh, modern=modern and write)
            db.execute("PRAGMA foreign_keys=ON")
            db.row_factory = sqlite3.Row
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                    log_schema.legacy_tables(db)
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
        if log_schema.schema(db) == log_schema.VERSION:
            return all_sessions(profile=profile, db=db)
        return db.execute(
            """SELECT * FROM sessions WHERE profile=? AND source='usb'
               ORDER BY id DESC""",
            (profile,),
        ).fetchall()


def session_row(profile, number=None):
    if profile is not None or number is None:
        check_profile(profile)
    with open_log() as db:
        if db is None:
            return None
        return db.execute(
            """SELECT * FROM sessions WHERE profile IS ? AND source='usb'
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


def migrate():
    """Явный переход со старой схемы без автоматического изменения при просмотре."""
    import sqlite3

    if not DATABASE.is_file():
        raise UsbError("Журнал ещё не создан.")
    try:
        with closing(
            sqlite3.connect(DATABASE.as_uri() + "?mode=rw", uri=True, timeout=2)
        ) as db:
            return _check(db, fresh=False, modern=True)
    except (OSError, sqlite3.Error):
        raise UsbError(
            "Перенос не выполнен. Проверьте журнал, свободное место и блокировки."
        ) from None


def all_sessions(*, number=None, latest=False, profile=None, db=None):
    if db is None:
        with open_log() as conn:
            return (
                []
                if conn is None
                else all_sessions(
                    number=number, latest=latest, profile=profile, db=conn
                )
            )
    if log_schema.schema(db) == 1:
        columns = "s.*, NULL AS vehicle_id, 'legacy' AS binding, 'usb' AS transport, NULL AS km, '' AS memo, NULL AS vehicle_name, 1 AS schema_version"
        join = ""
    else:
        columns = "s.*, c.name AS vehicle_name, 2 AS schema_version, COALESCE((SELECT new_binding FROM binding_log WHERE session_id=s.id ORDER BY change_id DESC LIMIT 1),s.binding) AS method"
        join = "LEFT JOIN vehicle_cards c ON s.vehicle_id=c.vehicle_id"
    sql = f"SELECT {columns} FROM sessions s {join} WHERE s.source='usb'"
    args = []
    if profile is not None:
        check_profile(profile)
        sql += " AND s.profile=?"
        args.append(profile)
    if number is not None:
        sql += " AND s.id=?"
        args.append(number)
    sql += " ORDER BY s.id DESC"
    return db.execute(sql + (" LIMIT 1" if latest else ""), args).fetchall()


def exact_session(number):
    if type(number) is not int or number < 1:
        raise UsbError("Укажите номер проверки.")
    rows = all_sessions(number=number)
    if not rows:
        raise UsbError("Проверка с таким номером не найдена.")
    return rows[0]


def session_name(row):
    if "vehicle_name" in row.keys() and row["vehicle_name"]:
        return row["vehicle_name"]
    if row["profile"] in PROFILES and (
        "binding" not in row.keys() or row["binding"] == "legacy"
    ):
        return PROFILES[row["profile"]] + " · ручная подпись"
    return "Без привязки"
