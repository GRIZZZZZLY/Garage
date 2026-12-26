"""Дополнительные условия хранятся отдельно от измерений в том же журнале."""

from dataclasses import asdict, replace
import json
from . import engine_log, series
from .results import Block, Result, Field
from .readiness import decode
from .review import Context
from .usb import UsbError


def save(item, c):
    save_many([(item, c)])


def save_many(entries):
    """Проверяем привязку и сохраняем условия пары в одной транзакции."""
    with engine_log.open_log(write=True, modern=True) as db:
        for item, context in entries:
            if item.origin != "journal" or item.source != "usb":
                raise UsbError("Для сохранения нужна запись журнала.")
            _save(db, item, context)


def _save(db, item, c):
    row = db.execute(
        "SELECT started,vehicle_id FROM sessions WHERE id=?", (item.session_id,)
    ).fetchone()
    if not row or tuple(row) != (item.started, item.vehicle_id):
        raise UsbError("Запись изменилась. Откройте её заново.")
    db.execute("""CREATE TABLE IF NOT EXISTS review_context(
            sid INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
            car INTEGER, started TEXT NOT NULL, data TEXT NOT NULL)""")
    db.execute(
        "INSERT OR REPLACE INTO review_context VALUES(?,?,?,?)",
        (
            item.session_id,
            item.vehicle_id,
            item.started,
            json.dumps(asdict(c), ensure_ascii=False),
        ),
    )


def load(item):
    if item.origin != "journal" or item.source != "usb":
        return Context()
    with engine_log.open_log() as db:
        if (
            db
            and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_context'"
            ).fetchone()
        ):
            row = db.execute(
                "SELECT data FROM review_context WHERE sid=? AND car IS ? AND started=?",
                (item.session_id, item.vehicle_id, item.started),
            ).fetchone()
            if row:
                try:
                    return Context(**json.loads(row[0]))
                except (TypeError, ValueError, RecursionError):
                    raise UsbError(
                        "Условия повреждены. Исходная проверка сохранена."
                    ) from None
    return Context()


def associated(item, other):
    return (
        other
        and other.kind == "monitor"
        and item.origin == other.origin == "journal"
        and item.source == other.source == "usb"
        and item.protocol == other.protocol
        and not any(
            dict(other.versions).get(addr, sw) != sw for addr, sw in item.versions
        )
        and (
            item.session_id == other.session_id
            or (item.vehicle_id and item.vehicle_id == other.vehicle_id)
        )
    )


def trace(item):
    row = engine_log.exact_session(item.session_id)
    try:
        if (row["started"], row["vehicle_id"], row["protocol"]) != (
            item.started,
            item.vehicle_id,
            item.protocol,
        ):
            raise ValueError
        data = json.loads(row["details"])
        doc = series.trace_document(item.protocol, data["trace"], data.get("marks", []))
        return series.check_trace(doc)
    except (ValueError, KeyError, TypeError, IndexError, RecursionError):
        raise UsbError("Запись мониторинга недоступна или изменилась.") from None


def monitor(item, doc):
    blocks = tuple(
        Block(addr, {})
        for addr in sorted({a for p in doc["points"] for a in p["values"]})
    )
    for point in doc["points"]:
        if point["pid"] == 1:
            for b in blocks:
                if b.address in point["values"]:
                    value = point["values"][b.address]
                    b.fields["0101"] = (
                        Field("missing")
                        if value is None
                        else Field("ok", decode(value))
                    )
    return replace(
        item, result=Result(None, item.source, item.protocol, item.status, blocks)
    )
