"""Разовый разбор режима 09. В журнал не попадают ни VIN, ни кадры режима 09."""

import hmac
import re
import secrets
from collections import defaultdict
from dataclasses import dataclass, field

from . import engine_log, history
from .obd import _frame, _isotp, _require
from .pids import lines
from .usb import UsbError, _check_cancel, _response


@dataclass(frozen=True)
class Match:
    message: str
    token: bytes | None = field(default=None, repr=False)
    vehicle: int | None = None
    witness: bytes | None = field(default=None, repr=False)
    fields: tuple = ()


def messages(reply, protocol):
    frames = defaultdict(list)
    for line in reply:
        address, data = _frame(line, protocol)
        frames[address].append(data)
    for address, chunks in frames.items():
        yield address, [_isotp(chunks)] if protocol in ("6", "7", "8", "9") else chunks


def supported(reply, protocol):
    addresses = set()
    for address, chunks in messages(reply, protocol):
        data = chunks[0]
        _require(len(chunks) == 1 and len(data) == 6 and data.startswith(b"\x49\x00"))
        if data[2] & 0x40:
            addresses.add(address)
    return addresses


def decode(reply, protocol, expected):
    values = set()
    seen = set()
    for address, chunks in messages(reply, protocol):
        _require(address in expected)
        seen.add(address)
        if protocol in ("6", "7", "8", "9"):
            _require(len(chunks) == 1 and chunks[0].startswith(b"\x49\x02\x01"))
            value = chunks[0][3:]
        else:
            _require(
                len(chunks) == 5
                and all(
                    len(c) == 7 and c[:3] == bytes([0x49, 2, i])
                    for i, c in enumerate(chunks, 1)
                )
            )
            data = b"".join(c[3:] for c in chunks)
            _require(data[:3] == bytes(3))
            value = data[3:]
        _require(re.fullmatch(rb"[A-HJ-NPR-Z0-9]{17}", value) and len(set(value)) > 1)
        values.add(value)
    _require(seen == expected and values)
    return values.pop() if len(values) == 1 else None


def _ask(device, command, cancel):
    wire = {"0900": b"0900\r", "0902": b"0902\r"}[command]
    _check_cancel(cancel)
    if device.write(wire) != len(wire):
        raise UsbError("Запрос идентификации передан не полностью.")
    data = _response(device, cancel, 4, 2048)
    if data.count(b">") != 1 or data.partition(b">")[2].strip():
        raise UsbError("Нарушена синхронизация при идентификации.")
    try:
        return lines(command, data, allow_no_data=True)
    except UsbError as exc:
        if exc.status == "unsupported":
            return ["NO DATA"]
        raise


def identify(device, protocol, cancel):
    reply = _ask(device, "0900", cancel)
    if reply == ["NO DATA"]:
        return Match("Поддержка VIN не подтверждена.")
    try:
        expected = supported(reply, protocol)
    except UsbError:
        return Match("Не удалось разобрать карту VIN.")
    if not expected:
        return Match("VIN не заявлен.")
    reply = _ask(device, "0902", cancel)
    if reply == ["NO DATA"]:
        return Match("VIN недоступен.")
    try:
        vin = decode(reply, protocol, expected)
    except UsbError:
        return Match("Неполный или некорректный VIN.")
    if not vin:
        return Match("Блоки сообщили разные VIN.")
    from .adapter_check import assembled

    assembled()
    try:
        return lookup(vin)
    except (OSError, UsbError):
        return Match(
            "Локальная идентификация недоступна. Проверка останется отдельной."
        )


def _exists(db):
    return (
        db is not None
        and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='vehicle_links'"
        ).fetchone()
    )


def _secret(create):
    path = engine_log.DATABASE.with_name("garage-vin.key")
    if create and not path.exists():
        with path.open("xb") as file:
            file.write(secrets.token_bytes(32))
    key = path.read_bytes()
    if len(key) != 32:
        raise UsbError("Проверьте локальный ключ распознавания.")
    return key


def lookup(vin):
    _require(re.fullmatch(rb"[A-HJ-NPR-Z0-9]{17}", vin) and len(set(vin)) > 1)
    with engine_log.open_log() as db:
        links = _exists(db)
        row = (
            db.execute("SELECT witness FROM vehicle_links LIMIT 1").fetchone()
            if links
            else None
        )
        key = _secret(not row)
        if row and not hmac.compare_digest(
            row[0], hmac.digest(key, b"garage/v1", "sha256")
        ):
            raise UsbError("Локальный ключ не соответствует журналу.")
        token = hmac.digest(key, vin, "sha256")
        car = (
            db.execute(
                "SELECT vehicle_id FROM vehicle_links WHERE token=?", (token,)
            ).fetchone()
            if links
            else None
        )
        from .passport import identify

        return Match(
            "Совпадение с карточкой."
            if car
            else "Новый автомобиль. Имя можно сохранить по желанию.",
            token,
            car[0] if car else None,
            hmac.digest(key, b"garage/v1", "sha256"),
            identify(vin),
        )


def attach(number, match, name=None, *, existing=None):
    if not match or not match.token:
        raise UsbError("Для этой проверки нет полного VIN.")
    with engine_log.open_log(write=True, modern=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS vehicle_links(
          vehicle_id INTEGER PRIMARY KEY REFERENCES vehicle_cards(vehicle_id),
          token BLOB NOT NULL UNIQUE,witness BLOB NOT NULL)""")
        try:
            witness = hmac.digest(_secret(False), b"garage/v1", "sha256")
        except OSError:
            raise UsbError("Не найден локальный ключ распознавания.") from None
        if (
            not match.witness
            or not hmac.compare_digest(witness, match.witness)
            or db.execute(
                "SELECT 1 FROM vehicle_links WHERE witness<>? LIMIT 1", (witness,)
            ).fetchone()
        ):
            raise UsbError(
                "Ключ распознавания изменился. Запись оставлена без привязки."
            )
        car = db.execute(
            "SELECT vehicle_id FROM vehicle_links WHERE token=?", (match.token,)
        ).fetchone()
        row = db.execute(
            "SELECT profile,binding,status FROM sessions WHERE id=?", (number,)
        ).fetchone()
        if (
            not row
            or row[0] is not None
            or row[1] != "none"
            or row[2] not in ("ok", "partial")
        ):
            raise UsbError("Проверка уже изменена или прервана.")
        if match.vehicle and car and car[0] == match.vehicle:
            key = car[0]
        elif not car and (name or existing) and match.vehicle is None:
            if existing is not None:
                if (
                    name
                    or type(existing) is not int
                    or not db.execute(
                        "SELECT 1 FROM vehicle_cards WHERE vehicle_id=? AND legacy_profile IS NULL AND vehicle_id NOT IN (SELECT vehicle_id FROM vehicle_links)",
                        (existing,),
                    ).fetchone()
                ):
                    raise UsbError("Карточка недоступна для распознавания.")
                key = existing
            else:
                key = history._save(db, None, history.validate_card(name))
            db.execute(
                "INSERT INTO vehicle_links VALUES(?,?,?)", (key, match.token, witness)
            )
        else:
            raise UsbError("Распознавание изменилось. Проверьте карточку.")
        history._bind(db, number, key, None, method="vin")
        return key


def forget(key):
    with engine_log.open_log(write=True, modern=True) as db:
        if _exists(db):
            db.execute("DELETE FROM vehicle_links WHERE vehicle_id=?", (key,))
