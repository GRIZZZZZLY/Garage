"""Книжка работ. Денежные значения в целых копейках, связи только по карточке."""

from dataclasses import dataclass, asdict, replace
from datetime import date
from decimal import Decimal
import json
import re
from . import engine_log, history
from .usb import UsbError

CATEGORIES = ("ТО", "Ремонт", "Шины", "Расходники", "Другое")
TODAY = date(2026, 12, 25)


@dataclass(frozen=True)
class Job:
    name: str
    day: str
    km: int
    category: str
    cents: int
    note: str = ""
    interval: int | None = None
    next_day: str = ""
    closed: bool = False
    prior: int | None = None

    @property
    def cost(self):
        return (
            f"{Decimal(self.cents) / 100:,.2f}".replace(",", " ").replace(".", ",")
            + " ₽"
        )

    @property
    def due(self):
        return self.km + self.interval if self.interval else None

    def summary(self):
        return (
            f"{self.day} · {self.name} · {self.km} км · {self.category} · {self.cost}"
        )

    def remaining(self, km, today):
        if self.closed:
            return "Выполнено повторно", False
        parts = []
        alert = False
        if self.due is not None:
            if km is None:
                parts.append("план " + str(self.due) + " км, уточните пробег")
            else:
                n = self.due - km
                parts.append(
                    f"{n} км"
                    if n > 0
                    else "срок по пробегу наступил"
                    if n == 0
                    else f"просрочено на {-n} км"
                )
                alert = n <= 1000
        if self.next_day:
            n = (date.fromisoformat(self.next_day) - today).days
            parts.append(
                f"{n} дн."
                if n > 0
                else "сегодня"
                if n == 0
                else f"просрочено на {-n} дн."
            )
            alert |= n <= 30
        return (" или ".join(parts) or "Повтор не назначен"), alert


def parse(name, day, km, category, cost, note="", interval="", next_day=""):
    name = history.clean(name, 70)
    note = history.clean(note, 500, multiline=True)
    if not name or category not in CATEGORIES or not re.fullmatch(r"[0-9]{1,7}", km):
        raise UsbError("Проверьте название, категорию и целый пробег.")
    if not re.fullmatch(r"[0-9]{1,9}([,.][0-9]{1,2})?", cost):
        raise UsbError("Цена в рублях, не более двух знаков после запятой.")
    try:
        if date.fromisoformat(day).isoformat() != day or (
            next_day
            and (
                date.fromisoformat(next_day).isoformat() != next_day or next_day <= day
            )
        ):
            raise ValueError
    except ValueError:
        raise UsbError(
            "Укажите дату ГГГГ-ММ-ДД. Повтор должен быть позже работы."
        ) from None
    if interval and (not re.fullmatch("[0-9]{1,7}", interval) or int(interval) <= 0):
        raise UsbError("Укажите положительный интервал в километрах.")
    return Job(
        name,
        day,
        int(km),
        category,
        int(Decimal(cost.replace(",", ".")) * 100),
        note,
        int(interval) if interval else None,
        next_day,
    )


class Book:
    def __init__(self, laboratory=None):
        self.lab = laboratory
        self.today = TODAY if laboratory else date.today()
        self.rows = {}
        if laboratory:
            self.rows[1] = (
                "demo-logan",
                Job(
                    "Замена масла и фильтра",
                    "2026-03-16",
                    75400,
                    "ТО",
                    485000,
                    interval=10000,
                    next_day="2027-03-16",
                ),
            )
            self.rows[2] = (
                "demo-kalina",
                Job(
                    "Замена масла и фильтра",
                    "2026-09-15",
                    108000,
                    "ТО",
                    370000,
                    interval=10000,
                    next_day="2027-09-15",
                ),
            )
            self.rows[3] = (
                "demo-logan",
                Job(
                    "Сезонная смена шин",
                    "2026-10-24",
                    82360,
                    "Шины",
                    240000,
                    next_day="2027-04-15",
                ),
            )
            self.rows[4] = (
                "demo-logan",
                Job(
                    "Замена салонного фильтра",
                    "2026-09-10",
                    81800,
                    "ТО",
                    96000,
                    interval=15000,
                ),
            )
        else:
            with engine_log.open_log() as db:
                if (
                    db
                    and db.execute(
                        "SELECT 1 FROM sqlite_master WHERE name='care_jobs'"
                    ).fetchone()
                ):
                    for row in db.execute("SELECT * FROM care_jobs"):
                        try:
                            self.rows[row["id"]] = (
                                row["vehicle"],
                                Job(**json.loads(row["data"])),
                            )
                        except (TypeError, ValueError):
                            raise UsbError("Запись обслуживания повреждена.") from None

    def entries(self, vehicle):
        return {
            key: j
            for key, (v, j) in sorted(
                self.rows.items(), key=lambda r: r[1][1].day, reverse=True
            )
            if vehicle == v
        }

    def save(self, vehicle, job, key=None, repeat=None):
        for number in (key, repeat):
            if number is not None and number not in self.entries(vehicle):
                raise UsbError("Выберите работу этой машины.")
        if (job is None and key is None) or (key is not None and repeat is not None):
            raise UsbError("Выберите одно действие с работой.")
        old = self.rows.copy()
        changed = old.copy()
        if job is None:
            _, removed = changed.pop(key)
            successor = next(
                (k for k, (v, j) in changed.items() if v == vehicle and j.prior == key),
                None,
            )
            if successor is not None:
                changed[successor] = (
                    vehicle,
                    replace(changed[successor][1], prior=removed.prior),
                )
            elif removed.prior in changed:
                v, parent = changed[removed.prior]
                if v == vehicle:
                    changed[removed.prior] = (v, replace(parent, closed=False))
        else:
            if repeat is not None:
                parent = old[repeat][1]
                if parent.closed or job.day < parent.day or job.km < parent.km:
                    raise UsbError("Проверьте дату и пробег повторной работы.")
                changed[repeat] = (vehicle, replace(parent, closed=True))
                job = replace(job, prior=repeat)
            if key is not None:
                job = replace(job, closed=old[key][1].closed, prior=old[key][1].prior)
            else:
                key = max(old, default=0) + 1
            changed[key] = (vehicle, job)
            for v, child in changed.values():
                if v == vehicle and child.prior is not None:
                    parent = changed[child.prior][1]
                    if child.day < parent.day or child.km < parent.km:
                        raise UsbError(
                            "Дата или пробег нарушают порядок выполненных работ."
                        )
        if self.lab:
            car = self.lab.cards[vehicle]
            if job and (car.km is None or car.km < job.km):
                self.lab.cards[vehicle] = replace(car, km=job.km)
        else:
            with engine_log.open_log(write=True, modern=True) as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS care_jobs(id INTEGER PRIMARY KEY,vehicle INTEGER NOT NULL REFERENCES vehicle_cards(vehicle_id),data TEXT NOT NULL)"
                )
                current = {
                    r["id"]: (r["vehicle"], Job(**json.loads(r["data"])))
                    for r in db.execute("SELECT * FROM care_jobs")
                }
                if current != old:
                    raise UsbError("Книжка изменилась. Откройте её заново.")
                if job:
                    db.execute(
                        "UPDATE vehicle_cards SET km=max(coalesce(km,0),?) WHERE vehicle_id=?",
                        (job.km, vehicle),
                    )
                for n in old.keys() - changed.keys():
                    db.execute("DELETE FROM care_jobs WHERE id=?", (n,))
                for n, (v, item) in changed.items():
                    if old.get(n) != (v, item):
                        db.execute(
                            "INSERT INTO care_jobs VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                            (n, v, json.dumps(asdict(item), ensure_ascii=False)),
                        )
        self.rows = changed
        return key

    def scheduled(self, vehicle, km):
        jobs = [
            (k, j)
            for k, j in self.entries(vehicle).items()
            if not j.closed and (j.due or j.next_day)
        ]

        def rank(pair):
            _, job = pair
            return min(
                (job.due - km) / 1000 if job.due and km is not None else float("inf"),
                (date.fromisoformat(job.next_day) - self.today).days / 30
                if job.next_day
                else float("inf"),
            )

        return sorted(jobs, key=rank)

    def reminders(self, cards):
        for key, (v, j) in self.rows.items():
            if v in cards:
                text, alert = j.remaining(cards[v].km, self.today)
                if alert:
                    yield key, v, j, text
