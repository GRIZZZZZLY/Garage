"""Подготовка, сверка с прибором и история. Модуль не обращается к адаптеру."""

import json
import re
from datetime import date
from decimal import Decimal

from .engine_log import all_sessions, check_profile, open_log, session_row, session_rows
from .obd import CODES, LIVE, UNITS
from .pids import KEY_PIDS
from .usb import UsbError
from .usb_report import decode, session_data

FIELDS = {
    "year": "Год выпуска",
    "generation": "Поколение",
    "market": "Рынок",
    "engine": "Двигатель",
    "gearbox": "Коробка передач",
    "trim": "Комплектация",
    "ecu": "Блок двигателя",
    "software": "Версия ПО блока",
    "source": "Источник сведений о блоке",
}
LIMITS = {"010C": (0, 16383.75), "0105": (-40, 215), "010D": (0, 255)}


def _has(db, table):
    return (
        db is not None
        and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        is not None
    )


def _text(value):
    if not isinstance(value, str) or not value.isprintable() or len(value) > 80:
        raise UsbError("Используйте обычный текст длиной до 80 символов.")
    if re.search(r"(?<![A-Z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Z0-9])", value.upper()):
        raise UsbError("Не указывайте VIN или личные данные.")
    return value.strip()


def _fields(values):
    if not isinstance(values, dict) or set(values) - FIELDS.keys() - {"unsupported_on"}:
        raise UsbError("Неизвестный формат карточки машины.")
    fields = {k: _text(v) for k, v in values.items() if v}
    if fields.get("year") and not re.fullmatch(r"[1-2][0-9]{3}", fields["year"]):
        raise UsbError("Укажите год четырьмя цифрами или оставьте поле пустым.")
    if (fields.get("ecu") or fields.get("software")) and not fields.get("source"):
        raise UsbError("Укажите источник сведений о блоке и версии ПО.")
    if fields.get("unsupported_on"):
        if not fields.get("ecu") or not fields.get("source"):
            raise UsbError(
                "Для отметки об отсутствии поддержки укажите блок и источник документации."
            )
        try:
            date.fromisoformat(fields["unsupported_on"])
        except ValueError:
            raise UsbError("Некорректная дата проверки документации.") from None
    return {k: v for k, v in fields.items() if v}


def vehicle(profile):
    check_profile(profile)
    with open_log() as db:
        if _has(db, "vehicles"):
            row = db.execute(
                "SELECT fields FROM vehicles WHERE profile=?", (profile,)
            ).fetchone()
            if row:
                try:
                    return _fields(json.loads(row["fields"]))
                except (ValueError, TypeError, RecursionError):
                    raise UsbError("Карточка машины повреждена.") from None
    return {}


def save_vehicle(profile, values, *, unsupported=False):
    check_profile(profile)
    if unsupported:
        values = {
            **values,
            "unsupported_on": vehicle(profile).get(
                "unsupported_on", date.today().isoformat()
            ),
        }
    fields = _fields(values)
    with open_log(write=True) as db:
        db.execute(
            """INSERT INTO vehicles(profile,fields) VALUES(?,?)
                      ON CONFLICT(profile) DO UPDATE SET fields=excluded.fields""",
            (profile, json.dumps(fields, ensure_ascii=False)),
        )


def _number(text):
    if not isinstance(text, str) or not re.fullmatch(
        r"-?[0-9]{1,5}([.,][0-9]{1,3})?", text.strip()
    ):
        raise UsbError("Нужно число с точкой или запятой, без единиц измерения.")
    return Decimal(text.strip().replace(",", "."))


def _codes(text):
    if not isinstance(text, str):
        raise UsbError("Неверный список кодов.")
    if text.strip().lower() == "нет":
        return []
    codes = re.split(r"[,\s]+", text.strip().upper())
    if not all(
        re.fullmatch(r"[PCBU][0-3][0-9A-F]{3}", c) and c != "P0000" for c in codes
    ) or len(set(codes)) != len(codes):
        raise UsbError("Укажите коды без повторов через пробел или напишите «нет».")
    return sorted(codes)


def readings(shot, address):
    return {
        q: r[address]["value"]
        for q, r in shot.results.items()
        if q in (*LIVE, *CODES)
        and address in r
        and r[address]["status"] in ("ok", "empty")
    }


def eligible(row):
    if row is None or row["source"] != "usb" or row["status"] not in ("ok", "partial"):
        raise UsbError("Нужен завершённый сеанс USB с ответами блока.")
    shot = decode(session_data(row))
    available = {}
    for page in shot.pages:
        values = readings(shot, page.address)
        if values.keys() & LIVE.keys() and values.keys() & CODES.keys():
            available[page.address] = values
    if not available:
        raise UsbError("Нужны показание и корректный ответ о кодах от одного блока.")
    return available


def evaluate(row, proof):
    """Сравниваем только один выбранный адрес. Допуск задаёт проверяющий."""
    address, pid = proof["address"], proof["pid"]
    values = eligible(row).get(address, {})
    if pid not in LIVE or pid not in values:
        raise UsbError("Выберите полученное показание блока двигателя.")
    reference, tolerance = _number(proof["reference"]), _number(proof["tolerance"])
    low, high = LIMITS[pid]
    if not low <= reference <= high or not 0 <= tolerance < high - low:
        raise UsbError("Показание или допуск вне диапазона параметра.")
    diff = abs(Decimal(str(values[pid])) - reference)
    matched = diff <= tolerance
    summary = [
        f"ЭБУ двигателя · {address} · сверка {proof['day']}",
        f"{KEY_PIDS[LIVE[pid]]} · Garage Lab {values[pid]}, прибор {reference}, разница {diff}, допуск {tolerance} {UNITS[LIVE[pid]]}",
    ]
    if set(proof["codes"]) != values.keys() & CODES.keys():
        raise UsbError("Сверьте все доступные группы кодов выбранного блока.")
    for q in CODES:
        if q not in values:
            summary.append(f"{q} · нет данных для сверки")
            continue
        listed = _codes(proof["codes"][q])
        equal = sorted(values[q]) == listed
        matched &= equal
        summary.append(
            f"{q} · "
            + ("совпадает" if equal else "расхождение")
            + " · прибор — "
            + (", ".join(listed) or "кодов нет")
        )
    summary.append(
        "Проверено по эталону в пределах указанных данных."
        if matched
        else "Есть расхождения. Совместимость не подтверждена."
    )
    return matched, "\n".join(summary)


def save_review(
    profile, number, *, address, pid, reference, tolerance, codes, instrument, confirmed
):
    if type(number) is not int or number < 1:
        raise UsbError("Выберите сеанс USB.")
    if confirmed is not True:
        raise UsbError("Подтвердите проверку машины и блока в сопоставимых условиях.")
    row = session_row(profile, number)
    instrument = _text(instrument)
    if not instrument:
        raise UsbError("Укажите название проверенного прибора или программы.")
    fields = (
        vehicle(profile)
        if profile
        and (row is None or "binding" not in row.keys() or row["binding"] == "legacy")
        else {}
    )
    if "unsupported_on" in fields:
        raise UsbError(
            "Ответ расходится с отметкой об отсутствии OBD-II. Проверьте карточку машины."
        )
    proof = dict(
        address=address,
        pid=pid,
        reference=reference,
        tolerance=tolerance,
        codes=codes,
        instrument=instrument,
        day=date.today().isoformat(),
        vehicle=fields,
    )
    if row is not None and "vehicle_id" in row.keys():
        proof.update(vehicle_id=row["vehicle_id"], binding=row["binding"])
    matched, summary = evaluate(row, proof)
    with open_log(write=True) as db:
        db.execute(
            """INSERT INTO inspections(session_id,profile,evidence) VALUES(?,?,?)
                      ON CONFLICT(session_id) DO UPDATE SET evidence=excluded.evidence,exported=0""",
            (row["id"], profile, json.dumps(proof, ensure_ascii=False)),
        )
    return matched, summary


def _reviews(profile):
    if profile is not None:
        check_profile(profile)
    with open_log() as db:
        if not _has(db, "inspections"):
            return {}
        return {
            r["session_id"]: r
            for r in db.execute(
                "SELECT * FROM inspections WHERE profile IS ?", (profile,)
            )
        }


def _saved(row, review):
    try:
        proof = json.loads(review["evidence"])
        date.fromisoformat(proof["day"])
        if not _text(proof["instrument"]):
            raise ValueError
        _fields(proof["vehicle"])
        matched, text = evaluate(row, proof)
        return proof, matched, text
    except (ValueError, KeyError, AttributeError, TypeError, RecursionError):
        raise UsbError("Не удалось проверить сохранённую сверку.") from None


def _same_link(row, proof):
    if "vehicle_id" not in row.keys():
        return True
    return (row["vehicle_id"], row["binding"]) == (
        proof.get("vehicle_id"),
        proof.get("binding", "legacy"),
    )


def saved_review(row):
    review = _reviews(row["profile"]).get(row["id"])
    if review:
        proof = _saved(row, review)[0]
        if _same_link(row, proof):
            return proof
    return None


def progress(profile, rows):
    reviews = _reviews(profile)
    rows = [r for r in rows if "binding" not in r.keys() or r["binding"] == "legacy"]
    fields = vehicle(profile)
    if fields.get("unsupported_on"):
        if any(r["status"] in ("ok", "partial") for r in rows):
            return "Ответ расходится с документацией"
        return "Не поддерживается · по документам"
    for row in rows:
        review = reviews.get(row["id"])
        if review:
            proof, matched, _ = _saved(row, review)
            if fields != proof["vehicle"]:
                return "Карточка изменена · нужна сверка"
            if not matched:
                return "Расхождение с прибором"
            if not review["exported"]:
                return "Сверено · сохраните отчёт"
            return f"Проверено по эталону · {proof['address']} · № {row['id']}"
    if any(row["status"] in ("ok", "partial") for row in rows):
        return "Получен ответ · нет сверки"
    return "Не проверено" if not rows else "Нет завершённого опроса"


def _changes(row, proof, reviews):
    """Ограничиваем сравнение совпадающей карточкой, протоколом и сверенным адресом."""
    address = proof["address"]
    current = eligible(row)[address]
    # В старом журнале сравнивались только две явно подтверждённые сверки.
    # После переноса дополнительно требуется одна и та же карточка.
    modern = "vehicle_id" in row.keys() and (
        "schema_version" not in row.keys() or row["schema_version"] == 2
    )
    if modern and row["vehicle_id"] is None:
        return "Предыдущей сопоставимой сверки нет."
    from .history import check_from_row, compatible

    after = check_from_row(row) if modern else None
    rows = (
        session_rows(row["profile"]) if row["profile"] is not None else all_sessions()
    )
    for old in rows:
        if old["id"] >= row["id"] or old["id"] not in reviews:
            continue
        if after is not None and not compatible(check_from_row(old), after, address):
            continue
        past, matched, _ = _saved(old, reviews[old["id"]])
        if (
            not matched
            or not _same_link(old, past)
            or old["protocol"] != row["protocol"]
            or past["address"] != address
            or past["vehicle"] != proof["vehicle"]
        ):
            continue
        before = eligible(old)[address]
        changes = [f"По сравнению со сверенным сеансом № {old['id']}"]
        for q in CODES:
            if q not in before or q not in current:
                changes.append(f"{q} · сравнение недоступно")
                continue
            added = sorted(set(current[q]) - set(before[q]))
            absent = sorted(set(before[q]) - set(current[q]))
            changes.append(
                f"{q} · появились в группе — {', '.join(added) or 'нет'}. Не повторились — {', '.join(absent) or 'нет'}."
            )
        changes.append("Отсутствие повторного кода не доказывает устранение причины.")
        return "\n".join(changes)
    return "Предыдущей сопоставимой сверки нет."


def review_text(row, *, private=False):
    reviews = _reviews(row["profile"])
    review = reviews.get(row["id"])
    if not review:
        return "Сверка с прибором не выполнена. Совместимость не подтверждена.", None
    proof, matched, text = _saved(row, review)
    if not _same_link(row, proof):
        return (
            "Привязка изменена. Старая сверка сохранена для исходной записи. Нужна повторная сверка.",
            None,
        )
    if private:
        text += "\nИсточник сверки — " + proof["instrument"]
    if matched:
        text += "\n\n" + _changes(row, proof, reviews)
    return text, review["evidence"]


def mark_exported(row, token):
    with open_log(write=True) as db:
        result = db.execute(
            """UPDATE inspections SET exported=1
            WHERE session_id=? AND profile IS ? AND evidence=?""",
            (row["id"], row["profile"], token),
        )
        if not result.rowcount:
            raise UsbError("Сверка изменилась. Сохраните отчёт заново.")
