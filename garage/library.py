"""Локальная библиотека симулятора. Все операции ограничены выбранным профилем."""

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from . import PROFILES, __version__
from .config import Configuration, compare
from .config_source import validate_config
from .json_file import check_local, read_json
from .paths import DATA, ROOT
from .source import SCENARIOS, Recording, check_time, parse_recording
from .workshop import Work, initial

DEFAULT_DB = DATA / "garage.sqlite3"
APP_ID = 0x47415247
SCHEMA = """
CREATE TABLE cars(
 profile TEXT PRIMARY KEY CHECK(profile IN ('logan','kalina')),
 source TEXT NOT NULL DEFAULT 'simulator' CHECK(source='simulator'),
 current TEXT NOT NULL, previous TEXT
);
CREATE TABLE trips(
 id INTEGER PRIMARY KEY, profile TEXT NOT NULL REFERENCES cars,
 source TEXT NOT NULL CHECK(source='simulator'), ecu TEXT NOT NULL,
 scenario TEXT NOT NULL, filename TEXT NOT NULL, payload TEXT NOT NULL,
 origin TEXT NOT NULL CHECK(origin IN ('example','import')),
 created TEXT NOT NULL, version TEXT NOT NULL,
 UNIQUE(profile,id), UNIQUE(profile,origin,payload)
);
CREATE TABLE positions(
 profile TEXT PRIMARY KEY, trip INTEGER NOT NULL, seconds INTEGER NOT NULL,
 metric INTEGER NOT NULL, touched TEXT NOT NULL,
 FOREIGN KEY(profile,trip) REFERENCES trips(profile,id)
);
CREATE TABLE snapshots(
 id INTEGER PRIMARY KEY, profile TEXT NOT NULL, trip INTEGER NOT NULL,
 seconds INTEGER NOT NULL, metric INTEGER NOT NULL, created TEXT NOT NULL,
 FOREIGN KEY(profile,trip) REFERENCES trips(profile,id)
);
CREATE TABLE jobs(
 id INTEGER PRIMARY KEY, profile TEXT NOT NULL REFERENCES cars, kind TEXT NOT NULL,
 day TEXT NOT NULL, km INTEGER NOT NULL, interval INTEGER NOT NULL,
 UNIQUE(profile,kind,day,km)
);
CREATE TABLE copies(
 id INTEGER PRIMARY KEY, profile TEXT NOT NULL REFERENCES cars,
 created TEXT NOT NULL, content TEXT NOT NULL
);
CREATE TABLE events(
 id INTEGER PRIMARY KEY, profile TEXT NOT NULL REFERENCES cars,
 created TEXT NOT NULL, action TEXT NOT NULL, old TEXT NOT NULL, new TEXT NOT NULL
);
"""


def _now():
    return datetime.now().astimezone().isoformat(timespec="microseconds")


@dataclass(frozen=True)
class Trip:
    id: int
    record: Recording
    freeze: dict | None


def _parse_trip(
    doc: dict, filename: str, profile: str | None
) -> tuple[Recording, dict | None]:
    rec = parse_recording(doc, Path(filename))
    if profile is not None and rec.profile != profile:
        raise ValueError(
            f"Запись относится к {PROFILES[rec.profile]}. Выберите эту машину."
        )
    freeze = doc.get("freeze")
    if freeze is not None:
        if (
            rec.scenario != "stored"
            or not isinstance(freeze, dict)
            or set(freeze) != {"code", "rpm", "coolant_c", "speed_kmh"}
            or freeze["code"] != "P0301"
            or any(
                type(freeze[key]) is not int
                for key in ("rpm", "coolant_c", "speed_kmh")
            )
        ):
            raise ValueError("Неверный учебный стоп-кадр.")
    return rec, freeze


def read_trip(path: Path) -> Trip:
    """Та же проверка, что при импорте, без записи в библиотеку."""
    record, freeze = _parse_trip(read_json(path), path.name, None)
    return Trip(0, record, freeze)


class Library:
    def __init__(self, path: Path = DEFAULT_DB, *, readonly=False):
        path = Path(path)
        check_local(path)
        if readonly:
            self.db = sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3
            )
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path, timeout=3)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            app = self.db.execute("PRAGMA application_id").fetchone()[0]
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if (
                not readonly
                and app == 0
                and version == 0
                and not self.db.execute("SELECT 1 FROM sqlite_master").fetchone()
            ):
                self._create()
            elif (app, version) != (APP_ID, 1):
                raise ValueError(
                    "Неизвестный формат или версия базы. Выберите другую базу Garage Lab."
                )
        except Exception:
            self.close()
            raise

    def _create(self):
        # При ошибке даже в последнем примере откатывается вся инициализация.
        with self.db:
            self.db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
            self.db.execute(f"PRAGMA application_id={APP_ID}")
            self.db.execute("PRAGMA user_version=1")
            for key in PROFILES:
                self.db.execute(
                    "INSERT INTO cars(profile,current) VALUES(?,?)",
                    (key, json.dumps(asdict(initial(key)))),
                )
                car = self.car(key)
                for scene in SCENARIOS:
                    car._insert(ROOT / "examples" / f"{key}-{scene}.json", "example")

    def car(self, profile: str):
        if profile not in PROFILES:
            raise ValueError("Неизвестный профиль.")
        return Car(self.db, profile)

    def last_profile(self):
        row = self.db.execute(
            "SELECT profile FROM positions ORDER BY touched DESC LIMIT 1"
        ).fetchone()
        return row[0] if row else "logan"

    def close(self):
        self.db.close()


@dataclass(frozen=True)
class Car:
    db: sqlite3.Connection
    profile: str

    def _one(self, sql, *args):
        row = self.db.execute(sql, (self.profile, *args)).fetchone()
        if row is None:
            raise ValueError("Запись не найдена в выбранном профиле.")
        return row

    def _insert(self, path: Path, origin: str) -> Trip:
        doc = read_json(path)
        rec, freeze = _parse_trip(doc, path.name, self.profile)
        payload = json.dumps(doc, sort_keys=True, ensure_ascii=False, allow_nan=False)
        self.db.execute(
            """INSERT INTO trips
            (profile,source,ecu,scenario,filename,payload,origin,created,version)
            VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(profile,origin,payload) DO NOTHING""",
            (
                self.profile,
                rec.source,
                rec.ecu,
                rec.scenario,
                path.name,
                payload,
                origin,
                _now(),
                __version__,
            ),
        )
        row = self._one(
            "SELECT id,filename FROM trips WHERE profile=? AND origin=? AND payload=?",
            origin,
            payload,
        )
        return Trip(row["id"], rec, freeze)

    def import_trip(self, path: Path) -> Trip:
        with self.db:
            trip = self._insert(path, "import")
            self._position(trip.id, trip.record.selected_s, 0)
            return trip

    def trips(self):
        return self.db.execute(
            """SELECT id,scenario,origin,filename,created FROM trips
                     WHERE profile=? ORDER BY origin DESC,
                     CASE WHEN origin='import' THEN -id ELSE id END""",
            (self.profile,),
        ).fetchall()

    def trip(self, trip_id: int) -> Trip:
        row = self._one(
            "SELECT payload,filename FROM trips WHERE profile=? AND id=?", trip_id
        )
        rec, freeze = _parse_trip(
            json.loads(row["payload"]), row["filename"], self.profile
        )
        return Trip(trip_id, rec, freeze)

    def position(self):
        row = self.db.execute(
            "SELECT trip,seconds,metric FROM positions WHERE profile=?", (self.profile,)
        ).fetchone()
        if row:
            return tuple(row)
        row = self._one(
            "SELECT id FROM trips WHERE profile=? AND origin='example' AND scenario='ok'"
        )
        return row["id"], 300, 0

    def _position(self, trip: int, seconds: int, metric: int):
        check_time(seconds, "снимка")
        if type(metric) is not int or metric not in range(3):
            raise ValueError("Неизвестный график.")
        self._one("SELECT id FROM trips WHERE profile=? AND id=?", trip)
        self.db.execute(
            """INSERT INTO positions VALUES(?,?,?,?,?)
            ON CONFLICT(profile) DO UPDATE SET trip=excluded.trip,seconds=excluded.seconds,
            metric=excluded.metric,touched=excluded.touched""",
            (self.profile, trip, seconds, metric, _now()),
        )

    def remember(self, trip: int, seconds: int, metric: int, *, snapshot=False):
        with self.db:
            self._position(trip, seconds, metric)
            if snapshot:
                self.db.execute(
                    "INSERT INTO snapshots(profile,trip,seconds,metric,created) VALUES(?,?,?,?,?)",
                    (self.profile, trip, seconds, metric, _now()),
                )
                self._trim("snapshots", 20)

    def _trim(self, table, limit):
        # Имена таблиц и лимиты задаёт только этот модуль.
        self.db.execute(
            f"""DELETE FROM {table} WHERE id IN
            (SELECT id FROM {table} WHERE profile=? ORDER BY id DESC LIMIT -1 OFFSET ?)""",
            (self.profile, limit),
        )

    def snapshots(self):
        return self.db.execute(
            """SELECT s.*, t.scenario FROM snapshots s JOIN trips t ON t.id=s.trip
            WHERE s.profile=? ORDER BY s.id DESC""",
            (self.profile,),
        ).fetchall()

    def add_work(self, work: Work):
        with self.db:
            cursor = self.db.execute(
                """INSERT INTO jobs(profile,kind,day,km,interval)
                VALUES(?,?,?,?,?) ON CONFLICT(profile,kind,day,km) DO NOTHING""",
                (self.profile, work.kind, work.day, work.km, work.interval),
            )
            if not cursor.rowcount:
                raise ValueError("Такая работа на эту дату и пробег уже есть.")

    def works(self):
        rows = self.db.execute(
            """SELECT id,kind,day,km,interval FROM jobs
            WHERE profile=? ORDER BY day DESC,km DESC,id DESC""",
            (self.profile,),
        )
        return [(row[0], Work(*row[1:])) for row in rows]

    def reminders(self):
        latest = {}
        for _, work in self.works():
            latest.setdefault(work.kind, work.next_km)
        return latest

    def remove_work(self, job: int):
        with self.db:
            if not self.db.execute(
                "DELETE FROM jobs WHERE profile=? AND id=?", (self.profile, job)
            ).rowcount:
                raise ValueError("Работа не найдена в этом профиле.")

    def _config(self, content: str) -> Configuration:
        config = validate_config(json.loads(content))
        if config.profile != self.profile:
            raise ValueError("Настройки принадлежат другой машине.")
        return config

    def config(self, *, previous=False):
        row = self._one("SELECT current,previous FROM cars WHERE profile=?")
        content = row["previous" if previous else "current"]
        return self._config(content) if content else None

    def apply(self, target: Configuration, action: str, *, expected: Configuration):
        new = json.dumps(asdict(target))
        target = self._config(new)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.config()
            if current != expected:
                raise ValueError("Настройки уже изменились. Обновите предпросмотр.")
            if not compare(current, target).changes:
                return False
            old = json.dumps(asdict(current))
            self.db.execute(
                "UPDATE cars SET previous=?, current=? WHERE profile=?",
                (old, new, self.profile),
            )
            self.db.execute(
                "INSERT INTO events(profile,created,action,old,new) VALUES(?,?,?,?,?)",
                (self.profile, _now(), action, old, new),
            )
            self._trim("events", 30)
            return True

    def backup(self):
        with self.db:
            self.db.execute(
                """INSERT INTO copies(profile,created,content)
                SELECT profile,?,current FROM cars WHERE profile=?""",
                (_now(), self.profile),
            )
            self._trim("copies", 10)

    def backups(self):
        return self.db.execute(
            "SELECT id,created FROM copies WHERE profile=? ORDER BY id DESC",
            (self.profile,),
        ).fetchall()

    def copy(self, copy_id: int):
        return self._config(
            self._one("SELECT content FROM copies WHERE profile=? AND id=?", copy_id)[0]
        )

    def events(self):
        rows = self.db.execute(
            "SELECT * FROM events WHERE profile=? ORDER BY id DESC", (self.profile,)
        )
        return [
            (
                r["created"],
                r["action"],
                compare(self._config(r["old"]), self._config(r["new"])),
            )
            for r in rows
        ]
