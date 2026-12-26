"""Карточки и история проверок. Этот модуль никогда не обращается к адаптеру."""

from dataclasses import dataclass
from datetime import datetime
import re

from . import engine_log, log_schema
from .inspection_text import STATE
from .obd import CODES
from .results import Result, from_document
from .usb import UsbError
from .usb_report import session_data


def clean(text, limit, *, multiline=False):
    if not isinstance(text, str):
        raise UsbError("Ожидался текст.")
    text = text.strip()
    if len(text) > limit or not all(
        c.isprintable() or (multiline and c == "\n") for c in text
    ):
        raise UsbError(f"Допустимо до {limit} знаков без служебных символов.")
    if re.search(r"(?<![A-Z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Z0-9])", text.upper()):
        raise UsbError("Не указывайте VIN и личные данные.")
    return text


def validate_card(name, km=None, year="", engine=""):
    name = clean(name, 45)
    year = clean(year, 4)
    if not name:
        raise UsbError("Укажите имя автомобиля.")
    if km is not None and (type(km) is not int or not 0 <= km <= 9999999):
        raise UsbError("Пробег — целое число от 0 до 9 999 999 км.")
    if year and (not re.fullmatch("[0-9]{4}", year) or not 1950 <= int(year) <= 2030):
        raise UsbError("Укажите год от 1950 до 2030 или оставьте поле пустым.")
    return name, km, year, clean(engine, 35)


@dataclass(frozen=True)
class Card:
    vehicle_id: int | str
    name: str
    km: int | None
    year: str = ""
    engine: str = ""
    suffix: str = ""
    legacy: bool = False
    recognized: bool = False


@dataclass(frozen=True)
class Check:
    session_id: int | str
    vehicle_id: int | str | None
    name: str
    started: str
    source: str
    transport: str
    binding: str
    status: str
    km: int | None
    memo: str
    protocol: str | None
    result: Result | None
    origin: str = "journal"

    @property
    def time(self):
        try:
            return datetime.fromisoformat(self.started)
        except (ValueError, TypeError):
            return None

    @property
    def date(self):
        return (
            self.time.strftime("%d.%m.%Y · %H:%M") if self.time else "Дата неизвестна"
        )

    @property
    def display_date(self):
        if self.origin == "demo" and self.time and self.time.month == 12:
            return self.time.strftime("%d дек. %Y · %H:%M")
        return self.date

    @property
    def codes(self):
        if self.result is None:
            return ()
        return tuple(dict.fromkeys(i.code for i in self.result.issues))

    @property
    def summary(self):
        if not self.result or self.status != "ok":
            return STATE.get(self.status, "Нет данных")
        if self.result.clean:
            return "Кодов нет"
        return f"Кодов · {len(self.codes)}" if self.codes else "Нет данных"


def check_from_row(row):
    try:
        result = from_document(session_data(row))
    except UsbError:
        # Карты поддержки, оборванные до 0100 и повреждённые записи остаются в истории.
        result = None
    return Check(
        row["id"],
        row["vehicle_id"],
        engine_log.session_name(row),
        row["started"],
        row["source"],
        row["transport"],
        row["method"] if "method" in row.keys() else row["binding"],
        row["status"],
        row["km"],
        row["memo"],
        row["protocol"],
        result,
    )


def catalog():
    with engine_log.open_log() as db:
        if db is None:
            return {}, []
        with db:
            db.execute("BEGIN")
            cards = {}
            if log_schema.schema(db) == log_schema.VERSION:
                links = set()
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='vehicle_links'"
                ).fetchone():
                    links = {
                        x[0] for x in db.execute("SELECT vehicle_id FROM vehicle_links")
                    }
                for r in db.execute("SELECT * FROM vehicle_cards ORDER BY vehicle_id"):
                    key = r["vehicle_id"]
                    cards[key] = Card(
                        key,
                        r["name"],
                        r["km"],
                        r["year"],
                        r["engine"],
                        legacy=bool(r["legacy_profile"]),
                        recognized=key in links,
                    )
            rows = engine_log.all_sessions(db=db)
    return cards, [check_from_row(row) for row in rows]


def search_text(r):
    return " ".join(
        (
            r.name,
            r.started,
            r.date,
            r.display_date,
            r.memo,
            r.transport,
            r.summary,
            *r.codes,
        )
    ).casefold()


def filtered(records, query="", vehicle="all", *, index=None):
    query = query.strip().casefold()
    return [
        r
        for r in records
        if (vehicle == "all" or vehicle == r.vehicle_id)
        and (
            not query
            or query in (index[r.session_id] if index is not None else search_text(r))
        )
    ]


def _save(db, key, values):
    if key is None:
        return db.execute(
            "INSERT INTO vehicle_cards(name,km,year,engine) VALUES(?,?,?,?)", values
        ).lastrowid
    if (
        type(key) is not int
        or not db.execute(
            "UPDATE vehicle_cards SET name=?,km=?,year=?,engine=? WHERE vehicle_id=?",
            (*values, key),
        ).rowcount
    ):
        raise UsbError("Карточка не найдена.")
    return key


def save_card(key=None, **fields):
    values = validate_card(**fields)
    with engine_log.open_log(write=True, modern=True) as db:
        return _save(db, key, values)


def save_memo(number, text):
    text = clean(text, 800, multiline=True)
    engine_log.exact_session(number)
    with engine_log.open_log(write=True, modern=True) as db:
        if not db.execute(
            "UPDATE sessions SET memo=? WHERE id=?", (text, number)
        ).rowcount:
            raise UsbError("Проверка не найдена.")


def bind(number, vehicle_id=None, *, new=None):
    """Только указанная проверка. Никакой связи с портом, профилем или будущими ответами."""
    engine_log.exact_session(number)
    values = validate_card(**new) if new is not None else None
    if vehicle_id is not None and (type(vehicle_id) is not int or values is not None):
        raise UsbError("Выберите одну карточку.")
    with engine_log.open_log(write=True, modern=True) as db:
        return _bind(db, number, vehicle_id, values)


def _bind(db, number, vehicle_id, values, method="manual"):
    old = db.execute(
        "SELECT vehicle_id,binding FROM sessions WHERE id=?", (number,)
    ).fetchone()
    if not old:
        raise UsbError("Проверка не найдена.")
    if values is not None:
        vehicle_id = _save(db, None, values)
    binding = "none" if vehicle_id is None else "manual"
    if tuple(old) == (vehicle_id, binding):
        return vehicle_id
    km = None
    if vehicle_id is not None:
        car = db.execute(
            "SELECT km FROM vehicle_cards WHERE vehicle_id=?", (vehicle_id,)
        ).fetchone()
        if car is None:
            raise UsbError("Карточка не найдена.")
        km = car["km"]
    db.execute(
        "UPDATE sessions SET vehicle_id=?,binding=?,km=? WHERE id=?",
        (vehicle_id, binding, km, number),
    )
    db.execute(
        """INSERT INTO binding_log(session_id,changed,old_vehicle,new_vehicle,old_binding,new_binding)
                  VALUES(?,?,?,?,?,?)""",
        (
            number,
            datetime.now().astimezone().isoformat(),
            old["vehicle_id"],
            vehicle_id,
            old["binding"],
            method if vehicle_id else binding,
        ),
    )
    return vehicle_id


def binding_history(number):
    with engine_log.open_log() as db:
        if db is None or log_schema.schema(db) == 1:
            return []
        return db.execute(
            "SELECT * FROM binding_log WHERE session_id=? ORDER BY change_id", (number,)
        ).fetchall()


def compatible(before, after, address):
    if (
        not before
        or not after
        or before.session_id == after.session_id
        or after.vehicle_id is None
        or before.vehicle_id != after.vehicle_id
        or before.origin != after.origin
        or before.source != after.source
        or before.origin not in ("demo", "journal")
        or not after.protocol
        or before.protocol != after.protocol
        or not before.result
        or not after.result
        or not before.time
        or not after.time
    ):
        return False
    if bool(before.time.tzinfo) != bool(after.time.tzinfo) or before.time >= after.time:
        return False
    for check in (before, after):
        if (
            check.source != ("fixture" if check.origin == "demo" else "usb")
            or check.result.source != check.source
            or check.result.protocol != check.protocol
            or not any(b.address == address for b in check.result.blocks)
        ):
            return False
    return bool(_groups(before.result.at(address), after.result.at(address)))


def _groups(first, last):
    valid = {"ok", "empty"}
    return [
        q for q in CODES if first.get(q).status in valid and last.get(q).status in valid
    ]


def comparable(records, results):
    """Достаточно самой ранней проверки с ответом по каждой группе кодов."""
    first = {}

    def keys(r):
        if not (
            r.result
            and r.time
            and r.vehicle_id is not None
            and r.protocol
            and r.result.protocol == r.protocol
            and r.result.source == r.source
        ):
            return
        for b in r.result.blocks:
            for q in _groups(b, b):
                yield (
                    r.vehicle_id,
                    r.origin,
                    r.source,
                    r.protocol,
                    bool(r.time.tzinfo),
                    b.address,
                    q,
                )

    for r in records:
        for key in keys(r):
            if key not in first or r.time < first[key].time:
                first[key] = r
    for r in results:
        seen = set()
        for key in keys(r):
            address = key[-2]
            if address not in seen and compatible(first.get(key), r, address):
                seen.add(address)
                yield r, address


def differences(before, after, address):
    if not compatible(before, after, address):
        raise UsbError(
            "Нужны более ранняя проверка той же машины, тот же источник, протокол и адрес ответа."
        )
    first, last = (check.result.at(address) for check in (before, after))
    lines = []
    known = _groups(first, last)
    for q in CODES:
        if q not in known:
            lines.append(f"{q} · сравнение недоступно. Не все ответы получены.")
    for code in sorted({i.code for b in (first, last) for i in b.issues}):
        old = {q for q in known if code in (first.get(q).value or ())}
        new = {q for q in known if code in (last.get(q).value or ())}
        if old and new and old != new:
            lines.append(
                f"{code} · смена групп: {', '.join(sorted(old))} → {', '.join(sorted(new))}."
            )
        elif old and new:
            lines.append(f"{code} повторился в тех же доступных группах.")
        elif old:
            lines.append(
                f"{code} не повторился при этой проверке."
                if len(known) == len(CODES)
                else f"{code} не повторился в группе {', '.join(sorted(old))}. По остальным группам данных недостаточно."
            )
        elif new:
            lines.append(
                f"{code} появился после прошлой проверки."
                if len(known) == len(CODES)
                else f"{code} появился в группе {', '.join(sorted(new))}. По остальным группам данных недостаточно."
            )
    return tuple(lines or ["Коды в доступных группах не изменились."])


def comparison_text(before, after, address):
    changes = differences(before, after, address)
    first, last = (check.result.at(address) for check in (before, after))
    return "\n".join(
        [
            f"{before.date} → {after.date} · Ответ {address}",
            *(f"{q} · {first.get(q).text} → {last.get(q).text}" for q in CODES),
            *changes,
            "Сравнение не заменяет сверку с прибором. Отсутствие повторного кода не доказывает устранение причины.",
        ]
    )


def record_text(row):
    title = f"№ {row['id']} · {engine_log.session_name(row)}"
    parts = [title]
    if "memo" in row.keys() and row["memo"]:
        parts.append("Заметка · " + row["memo"])
    if "binding" in row.keys() and row["binding"] != "legacy" and row["profile"]:
        parts.append("Первоначальная ручная подпись приведена в исходной записи.")
    parts.append(row["summary"])
    return "\n\n".join(parts)
