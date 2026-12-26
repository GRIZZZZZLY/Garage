"""Локальные описания. Данные не содержат команд, разрешения на чтение или программного кода."""

import json
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from . import __version__
from .capabilities import Definition, described
from .results import Field
from .usb import UsbError

PACKAGE = Path(__file__).with_name("reference") / "model-catalog.json"
DIGEST = "3b8af43bb79daecc7357b7607c38e8edb9a541d0eea03067adcfeb3407d6e424"
# В 4.5 формат и содержимое уже установленных описаний 4.0 не менялись.
BUNDLE_TARGET = {
    "4.0": "4.0",
    "4.5": "4.0",
    "4.6": "4.0",
    "5.5": "4.0",
    "6.0": "4.0",
    "6.1": "4.0",
    "6.1.1": "4.0",
    "6.2": "4.0",
}
BASE = "А"
CURRENT = "Б"
LABEL = "Снимок прочитанных значений"
UNKNOWN = "Нет описания"
STATES = (
    "Подтверждены",
    "Требуют проверки",
    UNKNOWN,
    "Не проверялись",
    "Не поддерживается",
)
IDENTITY = (
    "make",
    "model",
    "generation",
    "engine",
    "family",
    "hardware",
    "software",
    "address",
    "protocol",
    "bus",
)
FIELDS = set(IDENTITY) | {"id", "system", "need", "title", "revision", "test", "kind"}
MATRIX = (
    (
        "ELM327",
        "USB",
        "CAN · 6–9",
        "Общий OBD-II",
        "Модель · чтение и остановка",
        "Тесты мастера USB",
    ),
    (
        "ELM327",
        "USB",
        "K-Line · 3–5",
        "Общий OBD-II",
        "Модель · нужна поддержка линии",
        "Тесты декодера",
    ),
    (
        "Модель",
        "Bluetooth Classic SPP",
        "CAN · 6",
        "Только имитация",
        "Проверено на модели",
        "G35 · фрагменты, потеря связи, отмена",
    ),
    (
        "Модель",
        "Bluetooth LE",
        "CAN · 6",
        "Только имитация",
        "Проверено на модели",
        "G35 · фрагменты, потеря связи, отмена",
    ),
    (
        "Учебный",
        "USB",
        "CAN · 6, K-Line · 5",
        "Значение настройки",
        "Только в демо",
        "G36–G41 · синтетические исполнения",
    ),
)


@dataclass(frozen=True)
class Unit:
    vehicle: str
    make: str
    model: str
    generation: str
    engine: str
    family: str
    hardware: str
    software: str
    address: str
    protocol: str
    bus: str
    equipment: tuple
    source: str = "fixture"
    responded: bool = True
    conflict: bool = False

    @property
    def fields(self):
        return tuple(getattr(self, k) for k in IDENTITY)

    @property
    def key(self):
        return json.dumps(
            [self.vehicle, self.source, *self.fields, sorted(self.equipment)],
            ensure_ascii=False,
        )

    @property
    def title(self):
        return " · ".join(
            [
                self.make + " " + self.model + " " + self.generation,
                self.family or "Семейство неизвестно",
                self.software or "ПО неизвестно",
                self.bus,
            ]
        )


@dataclass(frozen=True)
class Link:
    channel: str = "usb"
    buses: tuple = ("CAN", "K-Line")
    protocols: tuple = ("6", "5")


@dataclass(frozen=True)
class Package:
    version: str = BASE
    rows: tuple = ()
    source: str = "Базовый OBD-II"
    license: str = "MIT"


def parse(raw):
    """До независимой подписи принимается только содержимое из этой сборки."""
    try:
        if not isinstance(raw, bytes) or len(raw) > 262144:
            raise ValueError
        raw = raw.replace(b"\r\n", b"\n")
        if sha256(raw).hexdigest() != DIGEST:
            raise ValueError
        d = json.loads(raw)
        if set(d) != {
            "format",
            "app",
            "version",
            "scope",
            "source",
            "license",
            "descriptions",
        } or (d["format"], d["app"], d["version"], d["scope"], d["license"]) != (
            "garage.descriptions.v1",
            BUNDLE_TARGET.get(__version__),
            CURRENT,
            "fixture",
            "MIT",
        ):
            raise ValueError
        rows = d["descriptions"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= 512:
            raise ValueError
        seen = set()
        for row in rows:
            if (
                set(row) != FIELDS
                or any(
                    not isinstance(v, str) or not v.strip() or len(v) > 96
                    for v in row.values()
                )
                or row["id"] in seen
                or not re.fullmatch("[a-z0-9-]+", row["id"])
                or row["kind"] != "indicator"
                or row["bus"] not in ("CAN", "K-Line")
                or row["protocol"] not in ("5", "6")
                or not re.fullmatch("G[0-9]{2}", row["test"])
            ):
                raise ValueError
            seen.add(row["id"])
        return Package(d["version"], tuple(rows), d["source"], d["license"])
    except (ValueError, TypeError, KeyError, RecursionError):
        raise UsbError(
            "Пакет повреждён, несовместим или не входит в эту сборку. Каталог не изменён."
        ) from None


def bundled():
    try:
        raw = PACKAGE.read_bytes()
    except OSError:
        raise UsbError(
            "Встроенный каталог недоступен. Базовые проверки сохранены."
        ) from None
    parse(raw)
    return raw


def applicable(unit, row):
    return (
        unit.source == "fixture"
        and bool(unit.vehicle)
        and not unit.conflict
        and unit.responded
        and unit.fields == tuple(row[k] for k in IDENTITY)
    )


def matching(package, unit):
    return [row for row in package.rows if applicable(unit, row)]


def changes(a, b, unit):
    def index(pkg):
        return {r["id"]: r for r in matching(pkg, unit)}

    old, new = index(a), index(b)
    return [
        ("Добавлено" if k not in old else "Удалено" if k not in new else "Изменено")
        + " · "
        + (new.get(k) or old[k])["title"]
        for k in sorted(old.keys() | new.keys())
        if old.get(k) != new.get(k)
    ]


def limitation(unit, link, row):
    if not applicable(unit, row):
        return "Исполнение блока изменилось или не подтверждено"
    if row["need"] not in unit.equipment:
        return "Не подтверждено требуемое оборудование"
    if link.channel != "usb":
        return "Канал не подтверждён для чтения настройки"
    if unit.bus not in link.buses:
        return "Адаптер не поддерживает линию " + unit.bus
    if unit.protocol not in link.protocols:
        return "Адаптер не поддерживает протокол " + unit.protocol
    return ""


@dataclass(frozen=True)
class Card:
    title: str
    system: str
    state: str
    result: str
    evidence: str
    readable: bool = False
    key: str = ""

    @property
    def availability(self):
        if not self.key:
            return "Неизвестно"
        if self.state == STATES[4]:
            return "Нужен другой интерфейс"
        if not self.readable:
            return "Есть описание"
        return "Прочитано" if self.state == STATES[0] else "Можно проверить"


def cards(package, unit, link=Link(), snapshot=None):
    rows = matching(package, unit)
    if not rows:
        reason = "Блок ответил. Описание версии " + unit.software + " отсутствует"
        if unit.conflict:
            reason = "Конфликт данных. Сверьте исполнение блока."
        elif not unit.responded:
            reason = "Нет ответа"
        elif not all(unit.fields):
            reason = "Возможна новая поддержка. Требуется повторная идентификация"
        elif unit.source != "fixture":
            reason = "Нет проверенного описания для этой версии."
        return [
            Card(
                unit.family or "Неизвестный блок",
                "Другие блоки",
                UNKNOWN if unit.responded else STATES[3],
                reason,
                unit.address + " · " + unit.bus + " · протокол " + unit.protocol,
            )
        ]
    out = []
    valid = (
        snapshot
        and snapshot.get("catalog") == package.version
        and snapshot.get("target") == unit.key
    )
    for row in rows:
        key = row["id"]
        reason = limitation(unit, link, row)
        obs = snapshot["values"].get(key) if valid else None
        status = obs["status"] if obs else "skipped"
        f = Field(status, obs.get("value") if obs else None)
        definition = Definition(
            unit.protocol,
            unit.address,
            unit.software,
            key,
            row["title"],
            package.source,
        )
        d = described(
            unit.protocol, unit.address, unit.software, [definition], {key: f}
        )[0]
        state = STATES[0] if status == "ok" else STATES[1]
        text = (
            " · ".join(filter(None, [d.state, d.value]))
            if status != "missing"
            else "Нет ответа"
        )
        if reason:
            text = reason
            state = STATES[3] if "оборудование" in reason else STATES[4]
        evidence = f"{unit.family} · {unit.address} · {unit.hardware} / {unit.software} · {unit.bus} · протокол {unit.protocol}\n{package.source} · {package.license} · {package.version} · {key} / {row['revision']} · {row['test']}"
        if obs:
            evidence += "\nПоследнее чтение · " + snapshot["date"]
        out.append(Card(d.title, row["system"], state, text, evidence, not reason, key))
    return sorted(out, key=lambda item: STATES.index(item.state))


def read_model(package, unit, link, consent, identify, fetch):
    """Интерфейс имитатора передаёт значения, без транспортных запросов."""
    if (
        consent is not True
        or unit.source != "fixture"
        or package != parse(bundled())
        or not matching(package, unit)
    ):
        raise UsbError("Требуется точное учебное описание и отдельное согласие.")
    rows = matching(package, unit)
    for row in rows:
        reason = limitation(unit, link, row)
        if reason:
            raise UsbError(reason)
    current = identify()
    if current != unit:
        raise UsbError(
            "Исполнение изменилось перед чтением. Сохранены только прежние сведения."
        )
    values = {}
    for row in rows:
        v = fetch(row["id"])
        if type(v) is bool:
            values[row["id"]] = {"status": "ok", "value": v}
        elif v is None:
            values[row["id"]] = {"status": "missing"}
        else:
            values[row["id"]] = {"status": "broken"}
        values[row["id"]]["title"] = row["title"]
    return dict(
        title=LABEL,
        target=unit.key,
        source="fixture",
        date=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        catalog=package.version,
        unit=unit.title,
        hardware=unit.hardware,
        protocol=unit.protocol,
        address=unit.address,
        values=values,
    )


def validate_snapshot(doc):
    try:
        if (
            doc["title"] != LABEL
            or doc["source"] != "fixture"
            or doc["catalog"] != CURRENT
            or not isinstance(doc["unit"], str)
            or not isinstance(doc["address"], str)
            or not isinstance(doc["target"], str)
        ):
            raise ValueError
        datetime.fromisoformat(doc["date"])
        if not isinstance(doc["values"], dict) or not doc["values"]:
            raise ValueError
        for key, entry in doc["values"].items():
            if (
                not isinstance(key, str)
                or not isinstance(entry, dict)
                or not isinstance(entry.get("title"), str)
            ):
                raise ValueError
            if entry["status"] == "ok":
                if type(entry.get("value")) is not bool:
                    raise ValueError
            elif entry["status"] not in ("broken", "missing") or "value" in entry:
                raise ValueError
    except (ValueError, TypeError, KeyError):
        raise UsbError("Учебный снимок повреждён.") from None


def snapshot_text(snapshot):
    lines = [
        LABEL,
        "Учебные данные · " + snapshot["date"],
        snapshot["unit"]
        + " · "
        + snapshot["address"]
        + " · каталог "
        + snapshot["catalog"],
    ]
    for key, entry in snapshot["values"].items():
        status = entry.get("status")
        v = entry.get("value")
        text = "Нет трактовки"
        if status == "missing":
            text = "Нет ответа"
        elif status == "ok" and type(v) is bool:
            text = "Включено" if v else "Выключено"
        lines.append(entry.get("title", key) + " · " + text)
    lines.append(
        f"Охват · {sum(v.get('status') == 'ok' for v in snapshot['values'].values())} из {len(snapshot['values'])} · логические значения без единиц"
    )
    return "\n".join(lines)


def compare_snapshots(first, last):
    if not first.get("target") or any(
        first.get(k) != last.get(k) for k in ("target", "catalog", "source")
    ):
        raise UsbError(
            "Выберите снимки одного исполнения, источника и версии каталога."
        )
    result = []
    for key in sorted(first["values"].keys() | last["values"].keys()):
        a, b = [s["values"].get(key, {}) for s in (first, last)]
        if all(
            x.get("status") == "ok" and type(x.get("value")) is bool for x in (a, b)
        ):
            result.append(
                key
                + " · "
                + ("Совпадает" if a["value"] == b["value"] else "Отличается")
            )
        else:
            result.append(key + " · Недостаточно данных")
    return "\n".join(result)


class Library:
    """Маленькая отдельная БД. Никаких изменений таблиц с результатами USB."""

    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def db(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS packages(id INTEGER PRIMARY KEY,payload BLOB)"
                )
                db.execute(
                    "CREATE TABLE IF NOT EXISTS seen(unit TEXT, feature TEXT, version TEXT, PRIMARY KEY(unit,feature,version))"
                )
                db.execute(
                    "CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY, target TEXT, doc TEXT)"
                )
                db.execute("BEGIN IMMEDIATE")
                yield db
        except (sqlite3.Error, OSError):
            raise UsbError(
                "Не удалось открыть хранилище каталога. Журнал проверок не изменён."
            ) from None

    def current(self):
        if not self.path.is_file():
            return Package()
        with self.db() as db:
            row = db.execute("SELECT payload FROM packages WHERE id=1").fetchone()
            return parse(row[0]) if row else Package()

    def install(self, raw):
        pkg = parse(raw)
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO packages VALUES(1,?)", (raw,))
        return pkg

    def rollback(self):
        with self.db() as db:
            db.execute("DELETE FROM packages")
        return Package()

    def notice(self, unit):
        if unit.source != "fixture" or not self.path.exists():
            return ""
        with self.db() as db:
            row = db.execute("SELECT payload FROM packages WHERE id=1").fetchone()
            if not row:
                return ""
            pkg = parse(row[0])
            count = sum(
                db.execute(
                    "INSERT OR IGNORE INTO seen VALUES(?,?,?)",
                    (
                        json.dumps(
                            [
                                unit.vehicle,
                                unit.family,
                                unit.address,
                                unit.hardware,
                                unit.software,
                            ]
                        ),
                        r["id"],
                        pkg.version,
                    ),
                ).rowcount
                for r in matching(pkg, unit)
                if r["need"] in unit.equipment
            )
        if not count:
            return ""
        size = "1 функция" if count == 1 else f"функций · {count}"
        return (
            "Появилась новая проверка. В каталоге появилась "
            + size
            + ". Для проверки нужно новое чтение"
        )

    def save(self, snapshot, *others):
        with self.db() as db:
            row = db.execute("SELECT payload FROM packages WHERE id=1").fetchone()
            if not row or parse(row[0]).version != snapshot["catalog"]:
                raise UsbError("Каталог изменился. Повторите выбор.")
            for doc in (snapshot, *others):
                validate_snapshot(doc)
                db.execute(
                    "INSERT INTO snapshots(target,doc) VALUES(?,?)",
                    (doc["target"], json.dumps(doc, ensure_ascii=False)),
                )

    def history(self, unit):
        if not self.path.is_file():
            return {}
        with self.db() as db:
            try:
                result = {}
                for n, value in db.execute(
                    "SELECT id,doc FROM snapshots WHERE target=? ORDER BY id DESC",
                    (unit.key,),
                ):
                    doc = json.loads(value)
                    if (
                        doc["target"] != unit.key
                        or doc["source"] != "fixture"
                        or doc["title"] != LABEL
                    ):
                        raise ValueError
                    validate_snapshot(doc)
                    snapshot_text(doc)
                    result[n] = doc
                return result
            except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
                raise UsbError("Учебный снимок повреждён.") from None


def examples():
    # Известные модели испытаний задаются независимо от установленных описаний.
    body = Unit(
        "lab-01",
        "Лаборатория",
        "Универсал",
        "III",
        "E3",
        "LAB-BODY",
        "B1",
        "S1",
        "7E9",
        "6",
        "CAN",
        ("lights",),
    )
    logan = Unit(
        "logan-01",
        "Renault",
        "Logan",
        "II",
        "Демо R",
        "LAB-R-ECM",
        "R1",
        "L1",
        "7E8",
        "6",
        "CAN",
        ("motor",),
    )
    kalina = Unit(
        "kalina-01",
        "Lada",
        "Kalina",
        "I",
        "Демо K1",
        "LAB-K-OLD",
        "K1",
        "K1",
        "10",
        "5",
        "K-Line",
        ("motor",),
    )
    return {
        "s1": body,
        "s2": replace(body, software="S2"),
        "incomplete": replace(body, software=""),
        "equipment": replace(body, equipment=()),
        "logan": logan,
        "logan2": replace(logan, software="L2"),
        "cluster": replace(
            logan,
            address="7E9",
            family="LAB-R-CLUSTER",
            hardware="R2",
            equipment=("panel",),
        ),
        "body": replace(
            logan,
            address="7EA",
            family="LAB-R-BODY",
            hardware="R3",
            equipment=("lights",),
        ),
        "old": kalina,
        "can": Unit(
            "kalina-02",
            "Lada",
            "Kalina",
            "II",
            "Демо K2",
            "LAB-K-ECM",
            "K2",
            "K2",
            "7E8",
            "6",
            "CAN",
            ("motor",),
        ),
        "ambiguous": replace(kalina, family=""),
        "generic": replace(
            kalina,
            vehicle="unknown",
            make="",
            model="",
            generation="",
            engine="",
            family="",
            hardware="",
            software="",
        ),
        "no": replace(logan, responded=False),
        "replaced": replace(logan, hardware="R4"),
        "conflict": replace(logan, conflict=True),
    }


def anonymous(item):
    """Только адрес, тип протокола и исходы стандартных запросов, без исходных строк."""
    return dict(
        format="garage.observation.v1",
        source="Учебные данные"
        if item.origin == "demo"
        else "Из файла"
        if item.origin == "file"
        else "Журнал USB",
        protocol=item.protocol,
        blocks=[
            dict(
                address=b.address,
                groups={
                    q: b.get(q).text
                    if b.get(q).status not in ("ok", "empty", "rejected")
                    else {
                        "ok": "Коды получены",
                        "empty": "Кодов нет",
                        "rejected": "Запрос отклонён",
                    }[b.get(q).status]
                    for q in ("03", "07", "0A")
                },
            )
            for b in item.result.blocks
        ],
    )


def inventory(item, previous=None):
    """Версии взяты только из снимков паспорта, без догадки о назначении адреса."""
    from .review import eligible

    old = dict(previous.versions) if eligible(previous, item) else {}
    new = dict(item.versions)
    prior = (
        {b.address for b in previous.result.blocks}
        if eligible(previous, item)
        else set()
    )
    now = {b.address for b in item.result.blocks}
    for addr in sorted(prior | now):
        a, b = old.get(addr), new.get(addr)
        state = "Нет данных для сравнения"
        if addr in prior and addr not in now:
            state = "Адреса нет в текущей записи"
        elif addr not in prior and prior:
            state = "Адреса нет в прежней записи"
        elif a and b:
            state = "Версии совпадают" if a == b else "Версии отличаются"
        yield addr, a or "Неизвестно", b or "Неизвестно", state
