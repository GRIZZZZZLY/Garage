"""Настройки только учебной панели. Не содержат диагностических адресов и команд."""

from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime
import json
import sqlite3
from . import PROFILES
from .config_source import validate_config
from .json_file import read_json
from .history import clean
from .usb import UsbError

FORMAT = "garage.config.v2"
LABELS = {
    "light": "Яркость подсветки",
    "delay": "Задержка освещения",
    "trip": "Маршрутный компьютер",
    "temp": "Температура воздуха",
    "clock": "Часы",
    "comfort": "Комфортный поворотник",
    "follow": "Свет после выхода",
}
APP = 0x47434647


def defaults(profile):
    if profile not in PROFILES:
        raise UsbError("Выберите учебный профиль.")
    return dict(
        light=80 if profile == "logan" else 60,
        delay=20 if profile == "logan" else 10,
        trip=False,
        temp=False,
        clock=False,
        comfort=False,
        follow=False,
    )


def parse(doc, profile):
    if (
        not isinstance(doc, dict)
        or profile not in PROFILES
        or doc.get("profile") != profile
    ):
        raise UsbError("Выберите копию этой учебной машины.")
    if doc.get("format") == "garage.config.v1":
        return dict(
            **asdict(validate_config(doc).settings), comfort=False, follow=False
        )
    if (
        set(doc) != {"format", "source", "profile", "settings"}
        or doc["format"] != FORMAT
        or doc["source"] != "simulator"
    ):
        raise UsbError("Неверная версия или источник конфигурации.")
    values = doc["settings"]
    if not isinstance(values, dict) or values.keys() != LABELS.keys():
        raise UsbError("Неверный набор параметров.")
    for key, v in values.items():
        if key in ("light", "delay"):
            ok = (
                type(v) is int
                and v % 5 == 0
                and (10 <= v <= 100 if key == "light" else 0 <= v <= 90)
            )
        else:
            ok = type(v) is bool
        if not ok:
            raise UsbError("Проверьте поле «" + LABELS[key] + "».")
    return dict(values)


def value(key, n):
    if key == "light":
        return str(n) + " %"
    if key == "delay":
        return str(n) + " с"
    return "включено" if n else "выключено"


def diff(a, b):
    return [
        title + " · " + value(k, a[k]) + " → " + value(k, b[k])
        for k, title in LABELS.items()
        if a[k] != b[k]
    ]


class PanelState:
    def __init__(self, path, profile):
        self.path = path
        self.profile = profile
        self.original = defaults(profile)
        self.revisions = []
        self.copies = []
        if path.exists():
            with self.db(False) as db:
                for k, stamp, operation, name, data in db.execute(
                    "SELECT id,stamp,operation,title,doc FROM changes WHERE profile=? ORDER BY id",
                    (profile,),
                ):
                    item = (k, stamp, name, parse(json.loads(data), profile))
                    (self.copies if operation == "copy" else self.revisions).append(
                        item
                    )
        self.current = self.revisions[-1][3] if self.revisions else self.original
        self.draft = self.current.copy()

    @contextmanager
    def db(self, write):
        try:
            if write:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            new = not self.path.exists()
            mode = "rwc" if write else "ro"
            with (
                closing(
                    sqlite3.connect(
                        self.path.absolute().as_uri() + "?mode=" + mode,
                        uri=True,
                        timeout=1,
                    )
                ) as db,
                db,
            ):
                if write:
                    db.execute("BEGIN IMMEDIATE")
                if new and write:
                    db.execute(
                        "CREATE TABLE changes(id INTEGER PRIMARY KEY,profile TEXT,stamp TEXT,operation TEXT,title TEXT,doc TEXT)"
                    )
                    db.execute(f"PRAGMA application_id={APP}")
                    db.execute("PRAGMA user_version=1")
                if (
                    db.execute("PRAGMA application_id").fetchone()[0] != APP
                    or db.execute("PRAGMA user_version").fetchone()[0] != 1
                ):
                    raise UsbError("Неизвестный формат учебной панели.")
                yield db
        except (sqlite3.Error, OSError):
            raise UsbError("Хранилище конфигурации недоступно.") from None

    def document(self, values):
        return dict(
            format=FORMAT, source="simulator", profile=self.profile, settings=values
        )

    def save(self, title, *, copy=False, target=None):
        title = clean(title, 45)
        if not title:
            raise UsbError("Введите имя копии.")
        doc = self.document(
            self.current if copy else self.draft if target is None else target
        )
        values = parse(doc, self.profile)
        if not copy and self.current == values:
            raise UsbError("Эти значения уже применены.")
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.db(True) as db:
            revision = db.execute(
                "SELECT max(id) FROM changes WHERE profile=? AND operation='apply'",
                (self.profile,),
            ).fetchone()[0]
            if revision != (self.revisions[-1][0] if self.revisions else None):
                raise UsbError("Версия изменилась в другом окне. Обновите список.")
            key = db.execute(
                "INSERT INTO changes(profile,stamp,operation,title,doc) VALUES(?,?,?,?,?)",
                (
                    self.profile,
                    stamp,
                    "copy" if copy else "apply",
                    title,
                    json.dumps(doc),
                ),
            ).lastrowid
        entry = (key, stamp, title, values)
        if copy:
            self.copies.append(entry)
        else:
            self.revisions.append(entry)
            self.current = values
            self.draft = values.copy()

    def export(self, path):
        with path.open("x", encoding="utf-8") as file:
            json.dump(self.document(self.current), file, ensure_ascii=False, indent=2)
        if self.load(path) != self.current:
            raise UsbError("Не удалось проверить сохранённую копию.")

    def load(self, path):
        return parse(read_json(path, max_bytes=16384), self.profile)
