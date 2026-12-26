"""Снимки обмена. Проверка одного адаптера не создаёт журнал автомобиля."""

import json
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime

from . import engine_log, series
from .adapter_check import ISSUES, MODES, RESULT, SETUP, SOURCE, Check, Exchange
from .obd import REQUESTS
from .usb import BAUDS, UsbError

_COMMANDS = {
    *SETUP,
    "ATI",
    "ATRV",
    "ATDPN",
    "ATPC",
    *REQUESTS,
    *(f"01{k:02X}" for k in (*range(0, 256, 32), *series.PIDS)),
}
_FORMAT = {
    "ATI": r"ELM327 v[0-9]{1,2}\.[0-9]{1,2}(?:\.[0-9]{1,2})?[a-zA-Z]?",
    "ATRV": r"[0-9]{1,2}\.[0-9]V",
    "ATDPN": r"A?[0-9ABC]",
}
_MAX = 4000000


def require(test):
    if not test:
        raise ValueError("Повреждён снимок адаптера.")


def validate(c):
    """Проверяется повторно перед экспортом, даже для снимка из памяти."""
    require(
        type(c) is Check
        and c.source in SOURCE
        and c.mode in MODES
        and type(c.baud) is int
        and c.baud in BAUDS
        and type(c.interval) is int
        and 1 <= c.interval <= 60000
    )
    require(c.issue == "" or c.issue in ISSUES)
    require(c.outcome in ("ok", "partial", "error", "cancelled"))
    require(type(c.isotp) is bool and c.protocol in ("", *tuple("3456789")))
    require(
        type(c.requested) is tuple
        and len(c.requested) <= len(series.PIDS)
        and all(type(pid) is int and pid in series.PIDS for pid in c.requested)
    )
    require(type(c.events) is list and len(c.events) <= 2500)
    require(
        c.sid is None
        and not c.started
        or type(c.sid) is int
        and c.sid > 0
        and datetime.fromisoformat(c.started)
    )
    require(datetime.fromisoformat(c.date))
    for e in c.events:
        require(type(e) is Exchange and e.command in _COMMANDS and e.status in RESULT)
        require(
            type(e.sample) is bool
            and type(e.start) in (float, int)
            and 0 <= e.start <= 86400
        )
        if e.interrupted_at is not None:
            require(
                type(e.interrupted_at) in (float, int)
                and e.start <= e.interrupted_at <= 86400
                and e.ms is None
            )
        for t in (e.ms, e.pause):
            require(t is None or type(t) in (float, int) and 0 <= t <= 86400000)
        require(type(e.blocks) is dict and len(e.blocks) <= 256)
        for a, s in e.blocks.items():
            require(
                re.fullmatch(r"[A-F0-9]{2}|7E[89A-F]|18DAF1[A-F0-9]{2}", a)
                and s in RESULT
            )
        require(
            e.value == ""
            or (
                e.command.startswith("AT")
                and e.status == "ok"
                and re.fullmatch(_FORMAT.get(e.command, "OK"), e.value)
            )
        )
    if c.protocol:
        page, answer = c.event("0100"), c.event("ATDPN")
        require(
            c.mode not in ("info", "probe")
            and page
            and page.status == "ok"
            and page.blocks
            and answer
            and answer.status == "ok"
            and answer.value in (c.protocol, "A" + c.protocol)
        )
        size = {"3": 2, "4": 2, "5": 2, "6": 3, "7": 8, "8": 3, "9": 8}[c.protocol]
        require(all(len(a) == size for a in c.addresses))
    require(not c.isotp or c.protocol in ("6", "7", "8", "9"))


@dataclass(frozen=True)
class Ref:
    date: str
    mode: str
    source: str
    sid: int | None
    started: str


def ref(c):
    return Ref(c.date, c.mode, c.source, c.sid, c.started)


@contextmanager
def _database(linked, write=False):
    if linked:
        with engine_log.open_log(write=write) as db:
            yield db
        return
    path = engine_log.DATABASE.with_suffix(".adapters.sqlite3")
    if not write and not path.is_file():
        yield None
        return
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
    with (
        closing(
            sqlite3.connect(
                path.as_uri() + ("?mode=rwc" if write else "?mode=ro"),
                uri=True,
                timeout=1,
            )
        ) as db,
        db,
    ):
        yield db


def _exists(db):
    return (
        db is not None
        and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='adapter_checks'"
        ).fetchone()
    )


def save(c):
    validate(c)
    data = json.dumps(asdict(c), separators=(",", ":"))
    require(len(data) <= _MAX)
    with _database(c.sid is not None, True) as db:
        if c.sid:
            require(
                db.execute(
                    "SELECT 1 FROM sessions WHERE id=? AND started=? AND source='usb'",
                    (c.sid, c.started),
                ).fetchone()
            )
        db.execute("""CREATE TABLE IF NOT EXISTS adapter_checks(
            date TEXT PRIMARY KEY,mode TEXT NOT NULL,source TEXT NOT NULL,
            sid INTEGER UNIQUE,started TEXT NOT NULL, payload TEXT NOT NULL)""")
        db.execute(
            "INSERT INTO adapter_checks VALUES (?,?,?,?,?,?)",
            (c.date, c.mode, c.source, c.sid, c.started, data),
        )


def record(c, task):
    """Поток проверки сохраняет результат только после освобождения порта."""
    from .adapter_check import observe

    try:
        return observe(c, task)
    finally:
        try:
            save(c)
        except (ValueError, TypeError, sqlite3.Error, OSError, UsbError):
            c.saved = False
        else:
            c.saved = True


def history(source):
    items = []
    for linked in (False, True):
        with _database(linked) as db:
            if not _exists(db):
                continue
            join = (
                " JOIN sessions s ON s.id=a.sid AND s.started=a.started AND s.source='usb'"
                if linked
                else " "
            )
            for row in db.execute(
                "SELECT a.date,a.mode,a.source,a.sid,a.started FROM adapter_checks a"
                + join
                + " WHERE a.source=? AND length(a.payload)<=?",
                (source, _MAX),
            ):
                item = Ref(*row)
                try:
                    when = datetime.fromisoformat(item.date)
                    if (
                        when.tzinfo
                        and item.mode in MODES
                        and (
                            (type(item.sid) is int and item.sid > 0)
                            if linked
                            else item.sid is None
                        )
                    ):
                        items.append(item)
                except (ValueError, TypeError):
                    continue
    return sorted(items, key=lambda r: datetime.fromisoformat(r.date), reverse=True)


def get(item):
    with _database(item.sid is not None) as db:
        if not _exists(db):
            return None
        row = db.execute(
            "SELECT payload FROM adapter_checks WHERE date=? AND length(payload)<=?",
            (item.date, _MAX),
        ).fetchone()
        if not row:
            return None
        data = json.loads(row[0])
        require(
            type(data) is dict
            and type(data.get("events")) is list
            and len(data["events"]) <= 2500
        )
        data["events"] = [Exchange(**e) for e in data["events"]]
        data["requested"] = tuple(data["requested"])
        c = Check(**data)
        require(ref(c) == item)
        validate(c)
        return c


def linked(sid, started):
    try:
        with engine_log.open_log() as db:
            if not _exists(db):
                return None
            row = db.execute(
                "SELECT date,mode,source,sid,started FROM adapter_checks WHERE sid=? AND started=?",
                (sid, started),
            ).fetchone()
        return get(Ref(*row)) if row else None
    except (
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
        RecursionError,
        UsbError,
        sqlite3.Error,
        OSError,
    ):
        return None


def remove(item):
    with _database(item.sid is not None, True) as db:
        require(_exists(db))
        cursor = db.execute(
            "DELETE FROM adapter_checks WHERE date=? AND source=? AND sid IS ? AND started=?",
            (item.date, item.source, item.sid, item.started),
        )
        require(cursor.rowcount == 1)


def vehicle(c):
    if c.sid:
        row = engine_log.exact_session(c.sid)
        if row["started"] == c.started:
            return row["vehicle_id"]


def conditions(c):
    from . import history, review_store

    if c.sid:
        row = engine_log.exact_session(c.sid)
        require(row["started"] == c.started)
        context = review_store.load(history.check_from_row(row))
        return context.phase, context.mode


def entry(c):
    from dataclasses import replace

    from . import diagnostic_log, history

    validate(c)
    if c.sid:
        try:
            row = engine_log.exact_session(c.sid)
            if row["started"] == c.started:
                linked_entry = diagnostic_log.load(history.check_from_row(row))
                return replace(linked_entry, adapter=c)
        except (
            UsbError,
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
            OverflowError,
        ):
            pass
    item = history.Check(
        "attempt",
        None,
        "",
        "",
        "usb",
        "usb",
        "none",
        c.outcome,
        None,
        "",
        c.protocol or None,
        None,
        origin="attempt",
        kind="attempt",
    )
    return diagnostic_log.Entry(item, adapter=c)
