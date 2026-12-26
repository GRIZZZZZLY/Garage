"""Автономный паспорт. Номер обрабатывается в памяти, кэшируются только справочники."""

from collections import defaultdict
from contextlib import closing
import csv
from functools import lru_cache
import hashlib
from pathlib import Path
import re
import sqlite3

from . import codes

ROOT = Path(__file__).with_name("reference")
DIGESTS = {
    "vpic.sqlite3": "9f0e0ad69d4491c5e5fae7ed2e28ccbc51af26ee02d70fecb7367ccf1637b356",
    "makes-models.csv": "a5b14e3a2a5c847c460b2912893ddf3f585bf39f367e88f8d098cef0c18fbbd5",
    "engines.csv": "7a540dd03c2f0a009f88355c7b22997e186b15beb67e4a3258a9b06cf40bd43e",
}
LABELS = dict(
    make="Марка",
    model="Модель",
    generation="Поколение",
    engine="Двигатель",
    model_year="Модельный год",
    year="Год выпуска",
    manufacturer="Производитель",
    trim="Комплектация",
    produced="Дата выпуска",
)
AUTO = "Определено по справочнику"
ASK = "Нужно уточнить"
USER = "Указано владельцем"
READ = "Получено от автомобиля"
UNKNOWN = "Неизвестно"
YEARS = "ABCDEFGHJKLMNPRSTVWXY123456789"
US = "NHTSA vPIC · США · 12.2026"
RU = "Заводская маркировка · Россия"


@lru_cache(maxsize=12)
def _verified(path, digest, stamp):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def stamp(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def verified(path):
    digest = codes.SHA256 if path == codes.REFERENCE else DIGESTS[path.name]
    return _verified(path, digest, stamp(path))


def connect(path):
    if not verified(path):
        raise ValueError
    return closing(
        sqlite3.connect(
            path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0
        )
    )


def field(key, values, evidence, *, hint=False):
    options = sorted(set(filter(None, values)))
    exact = len(options) == 1 and not hint
    return dict(
        key=key,
        name=LABELS[key],
        value=options[0] if exact else None,
        options=[] if exact else options,
        status=AUTO if exact else ASK,
        evidence=evidence,
        catalog="3.2",
    )


def regional(vin):
    if re.fullmatch(r"X7L4SRA(?:V4|VE|T4|TB|Y4)\d{8}", vin):
        return [
            field(k, [v], RU + " · Renault, 4SR")
            for k, v in dict(
                manufacturer="Автофрамос / Renault Россия",
                make="Renault",
                model="Logan",
                generation="II (L52)",
            ).items()
        ] + [
            field(
                "engine",
                ["K4M", "K7M", "H4M"],
                "Семейство Logan II · сверить маркировку",
                hint=True,
            )
        ]
    if not re.fullmatch(r"XTA\d{6}[A-Z0-9][0YU]\d{6}", vin) or vin[9] not in YEARS:
        return []
    year = 2010 + YEARS.index(vin[9])
    if year > 2027:
        year -= 30
    first = vin[3:9] in ("111730", "111830", "111930") and 2004 <= year <= 2013
    second = re.fullmatch(r"219[24][12357]0", vin[3:9]) and 2013 <= year <= 2018
    if not (first or second):
        return []
    source = RU + " · LADA Kalina"
    rows = [
        field(k, [v], source)
        for k, v in dict(
            make="LADA", manufacturer="АВТОВАЗ", model_year=str(year)
        ).items()
    ]
    if year == 2018:
        return rows + [
            field("model", ["Kalina", "Granta"], "Смена семейства в 2018 г.", hint=True)
        ]
    return rows + [
        field("model", ["Kalina"], source),
        field("generation", ["I" if first else "II"], source),
        field(
            "engine",
            ["11183", "21126"] if first else ["11186", "21116", "21126", "21127"],
            "Семейство Kalina · сверить маркировку",
            hint=True,
        ),
    ]


def checksum(vin):
    digits = vin.translate(
        str.maketrans("ABCDEFGHJKLMNPRSTUVWXYZ", "12345678123457923456789")
    )
    return "0123456789X"[
        sum(
            int(c) * w
            for c, w in zip(
                digits, (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
            )
        )
        % 11
    ]


def _us(db, vin):
    prefix = vin[:3] + (vin[11:14] if vin[2] == "9" else "")
    links = db.execute("SELECT * FROM link WHERE prefix=?", (prefix,)).fetchall()
    if not links:
        return []
    manufacturers = {row[1] for row in links}
    partial = (
        [
            field(
                "manufacturer",
                manufacturers,
                US + " · только код производителя",
                hint=True,
            )
        ]
        if any(manufacturers)
        else []
    )
    if vin[9] not in YEARS or checksum(vin) != vin[8] or not vin[-4:].isdigit():
        return partial
    patterns = vin[3:8] + vin[9:]
    start = 1980 + YEARS.index(vin[9])
    matches = []
    rules = defaultdict(set)
    for _, company, kind, makes, schema, first, last in links:
        years = {
            str(y)
            for y in (start, start + 30)
            if max(1981, first) <= y <= min(2027, last)
            and (kind != 2 or (y < 2010) == vin[6].isdigit())
        }
        if not years:
            continue
        row = defaultdict(set)
        row["model_year"] = years
        if company:
            row["manufacturer"].add(company)
        for mask, element, value, brands, rule in db.execute(
            "SELECT mask,kind,value,makes,rule FROM fact WHERE schema_id=? AND kind IN (18,28,38)",
            (schema,),
        ):
            slots = mask.split(".")
            if len(slots) > len(patterns) or any(
                t != "*" and c not in t for t, c in zip(slots, patterns)
            ):
                continue
            if element == 28:
                allowed = set(makes.split("|")) - {""}
                names = set(brands.split("|")) - {""}
                if allowed and names:
                    names &= allowed
                    if not names:
                        continue
                row["make"].update(names or allowed)
            if element == 18 and (
                value.casefold() in makes.casefold().split("|") or value == "4-Value"
            ):
                continue
            if value and value.casefold() not in (
                "not applicable",
                "other",
                "unknown",
                "n/a",
            ):
                key = {18: "engine", 28: "model", 38: "trim"}[element]
                row[key].add(value)
                row["rules_" + key].add(rule)
        if row["model"]:
            matches.append(row)
            for element in ("engine", "model", "trim"):
                rules[element].update(row["rules_" + element])
    if not matches:
        return partial
    rows = []
    for key in LABELS:
        values = set().union(*(m.get(key, ()) for m in matches))
        if values:
            item = field(key, values, US, hint=not all(m.get(key) for m in matches))
            item["rules"] = sorted(rules[key] or rules["model"])
            rows.append(item)
    return rows


def identify(raw):
    """Только полный согласованный ответ. Путь к файлу и VIN в результат не входят."""
    if not re.fullmatch(rb"[A-HJ-NPR-Z0-9]{17}", raw) or len(set(raw)) < 2:
        return ()
    vin = raw.decode("ascii")
    local = regional(vin)
    if local:
        return tuple(local)
    try:
        with connect(ROOT / "vpic.sqlite3") as db:
            rows = _us(db, vin)
            if rows:
                return tuple(rows)
    except (OSError, ValueError, sqlite3.Error):
        pass
    try:
        with connect(codes.REFERENCE) as db:
            found = db.execute(
                "SELECT manufacturer_hint FROM wmi WHERE prefix=?", (vin[:3],)
            ).fetchone()
            if found:
                return (
                    field(
                        "manufacturer",
                        found,
                        "opencars · только код производителя",
                        hint=True,
                    ),
                )
    except (OSError, ValueError, sqlite3.Error):
        pass
    return ()


@lru_cache(maxsize=2)
def _csv(path, stamp):
    if not verified(path):
        return ()
    with path.open(encoding="utf-8", newline="") as stream:
        return tuple(
            (
                r["make"],
                r["model"],
                r.get("generation", ""),
                r.get("engine_label", ""),
                int(r.get("gen_year_start") or 0),
                int(r.get("gen_year_end") or 9999),
            )
            for r in csv.DictReader(stream)
        )


def choices():
    """Подсказки не участвуют в распознавании и не становятся фактом при одном варианте."""
    rows = []
    missing = []
    for name in DIGESTS:
        path = ROOT / name
        try:
            if name.endswith(".csv"):
                data = _csv(path, stamp(path))
                if not data:
                    raise ValueError
                rows.extend(data)
            elif not verified(path):
                raise ValueError
        except (OSError, ValueError, csv.Error, KeyError):
            missing.append(name)
    try:
        with connect(codes.REFERENCE) as db:
            for make, model, gen, start, end, engines in db.execute(
                "SELECT make,model,generation,year_from,year_to,engine_codes FROM vehicle_hint"
            ):
                rows.extend(
                    (make, model, gen, item.strip(), start, end)
                    for item in engines.split(",")
                )
    except (OSError, ValueError, sqlite3.Error):
        missing.append("garage-reference.sqlite3")
    return rows, missing


def suggest(rows, make="", model="", year=""):
    year = int(year) if re.fullmatch("[0-9]{4}", year) else None
    result = defaultdict(set)
    for brand, name, gen, motor, start, end in rows:
        result["make"].add(brand)
        if brand.casefold() != make.casefold():
            continue
        result["model"].add(name)
        if name.casefold() != model.casefold() or (year and not start <= year <= end):
            continue
        if gen:
            result["generation"].add(gen)
        if motor:
            result["engine"].add(motor)
    return result


def fields(info):
    items = info.get("fields")
    if not isinstance(items, list):
        return {}
    return {
        f["key"]: f
        for f in items
        if isinstance(f, dict)
        and isinstance(f.get("key"), str)
        and f["key"] in LABELS
        and f.get("status") in (AUTO, ASK)
        and isinstance(f.get("evidence"), str)
        and isinstance(f.get("value") or "", str)
        and isinstance(f.get("options"), list)
        and all(isinstance(s, str) for s in f["options"])
    }


def title(info, owner=None):
    rows = fields(info)
    owner = owner if isinstance(owner, dict) else {}
    names = []
    conflict = False
    for key in ("make", "model", "generation"):
        known = rows.get(key, {}).get("value")
        manual = owner.get(key)
        if manual and known and manual.casefold() != known.casefold():
            conflict = True
        if manual or (known and not conflict):
            names.append(manual or known)
    return " ".join(names)


def versions(info, result):
    raw = info.get("versions")
    if not isinstance(raw, dict) or not result:
        return ()
    return tuple(
        (b.address, raw[b.address])
        for b in result.blocks
        if re.fullmatch("[0-9A-F]{3}|[0-9A-F]{8}", b.address)
        and isinstance(raw.get(b.address), str)
        and re.fullmatch(r"[\w .+/-]{1,48}", raw[b.address])
        and raw[b.address].strip()
    )


def change(before, after):
    if not before or not before.result or not after.result:
        return ""
    if before.protocol != after.protocol:
        reason = "Изменился протокол"
    elif {b.address for b in before.result.blocks} != {
        b.address for b in after.result.blocks
    }:
        reason = "Изменился список ответивших блоков"
    elif dict(before.versions) != dict(after.versions):
        reason = "Изменилась версия ПО блока или данные о версии неполны"
    else:
        return ""
    return (
        reason
        + ". Повторно проверьте блок. Прежние описания и показания не применяются."
    )
