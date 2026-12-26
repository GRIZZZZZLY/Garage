"""Происхождение проверки и границы поиска предыдущих появлений кода."""

from dataclasses import dataclass
from datetime import datetime

from garage.results import Result, from_document, from_trip
from garage.engine_log import session_name
from garage.history import compatible, check_from_row
from garage.usb import UsbError
from garage.usb_report import session_data
from .demo_data import fixture
from .simulation import METHODS


def stamp(record):
    try:
        return datetime.fromisoformat(record["started"]).strftime("%d.%m.%Y · %H:%M")
    except (ValueError, TypeError):
        return "Дата неизвестна"


@dataclass(frozen=True)
class Study:
    result: Result
    origin: str
    caption: str
    method: str = "Из файла"
    session: int | str | None = None
    rows: tuple = ()
    original: tuple = ()
    owner: str = ""
    record: object = None

    @classmethod
    def demo(cls, win):
        d = win.demo
        source = win.lab.sources[d.session]
        return cls(fixture(d.kind), "demo", d.stamp, METHODS[source.method], d.session)

    @classmethod
    def trip(cls, win):
        t = win.seconds
        return cls(
            from_trip(win.trip, t),
            "trip",
            f"Учебная поездка · {t // 60:02}:{t % 60:02}",
            "Симулятор 0.1",
            win.trip.id,
        )

    @classmethod
    def journal(cls, record, rows):
        from garage.capabilities import metadata

        info = metadata(record)
        result = from_document(
            session_data(record),
            explanations=info.get("explanations"),
            self_tests=info.get("self_tests"),
        )
        return cls(
            result,
            "journal",
            f"Журнал USB · № {record['id']} · {stamp(record)}",
            "USB",
            record["id"],
            tuple(rows),
            owner=session_name(record),
            record=record,
        )

    @classmethod
    def file(cls, doc, title, text):
        result = from_document(doc)
        kind = "Учебные данные" if result.source == "fixture" else "Запись USB"
        from uuid import uuid4

        return cls(
            result,
            "file",
            kind + " · Из файла",
            session="file-" + uuid4().hex,
            original=(title, text),
        )

    def earlier(self, win, issue):
        """Старые USB-сеансы сгруппированы по выбранному вручную профилю, без VIN."""
        if self.origin == "demo":
            current = win.lab.check(self.session)
            for prior in win.lab.catalog()[1]:
                if not compatible(prior, current, issue.address):
                    continue
                d = win.lab.record(prior.session_id)
                for a in d.issues:
                    if (a.code, a.address) == (issue.code, issue.address):
                        num = (
                            f" · № {d.session.split('-')[-1]}"
                            if d.session.startswith("demo-")
                            else ""
                        )
                        yield f"{d.stamp}{num} · {a.group}"
        elif self.origin == "journal":
            modern = "vehicle_id" in self.record.keys() and (
                "schema_version" not in self.record.keys()
                or self.record["schema_version"] == 2
            )
            current = check_from_row(self.record) if modern else None
            for row in self.rows:
                if current is not None:
                    if not compatible(check_from_row(row), current, issue.address):
                        continue
                elif (
                    row["id"] >= self.session
                    or row["profile"] != self.result.profile
                    or row["protocol"] != self.result.protocol
                ):
                    continue
                try:
                    other = from_document(session_data(row))
                except UsbError:
                    continue
                for a in other.issues:
                    if (a.code, a.address) == (issue.code, issue.address):
                        yield f"{stamp(row)} · № {row['id']} · {a.group}"


@dataclass
class Selection:
    """Выбор владельца живёт дольше страницы. Состояние порта от него не зависит."""

    study: Study | None = None
    record: object = None
    ticket: int = 0
    stage: str = "idle"
    link: str = "idle"
    attempted: bool = False

    def new_request(self):
        self.ticket += 1
        return self.ticket

    def choose(self, study=None, record=None):
        self.new_request()
        self.study, self.record = study, record
        self.attempted = False

    @property
    def origin(self):
        return (
            self.study.origin
            if self.study
            else "journal"
            if self.record is not None
            else "none"
        )

    @property
    def sid(self):
        if self.record is not None:
            return self.record["id"]
        return self.study.session if self.study else None

    @property
    def vehicle(self):
        return (
            self.record["vehicle_id"]
            if self.record is not None and "vehicle_id" in self.record.keys()
            else None
        )

    @property
    def kind(self):
        from garage.capabilities import metadata

        return "basic" if self.study else metadata(self.record).get("kind")

    def as_check(self):
        from garage.history import Check

        result = self.study.result
        return Check(
            self.sid,
            None,
            self.study.caption,
            "",
            result.source,
            "file",
            "none",
            result.status,
            None,
            "",
            result.protocol,
            result,
            origin="file",
        )


def load_selection(sid):
    from garage.engine_log import all_sessions
    from garage.capabilities import metadata

    rows = all_sessions()
    record = next((r for r in rows if r["id"] == sid), None)
    if record is None:
        raise UsbError("Проверка не найдена в журнале.")
    study = None
    if metadata(record).get("kind") == "basic" and record["protocol"]:
        study = Study.journal(record, rows)
    return Selection(study, record)
