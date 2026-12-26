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
        result = from_document(session_data(record))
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
        return cls(result, "file", kind + " · Из файла", original=(title, text))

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
            if modern:
                current = check_from_row(self.record)
            for row in self.rows:
                if modern:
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
