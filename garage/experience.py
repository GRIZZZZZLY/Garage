"""Личная история. Ни одно значение из неё не служит заводским допуском."""

from dataclasses import dataclass
from datetime import date
import json
from statistics import median

from . import display, engine_log, review
from .history import clean
from .inspection import LIMITS
from .results import number
from .usb import UsbError

MINIMUM = 5


def same_car(a, b):
    return bool(
        b.vehicle_id
        and a.vehicle_id == b.vehicle_id
        and a.origin == b.origin
        and a.source == b.source == {"demo": "fixture", "journal": "usb"}.get(b.origin)
    )


def value(r, addr, q):
    if not r.result or r.status != "ok" or r.result.status != "ok" or r.kind != "basic":
        return None
    block = next((b for b in r.result.blocks if b.address == addr), None)
    if not block:
        return None
    f = block.get(q)
    lo, hi = LIMITS[q]
    if (
        f.status == "ok"
        and f.unit == display.UNITS[q]
        and type(f.value) in (float, int)
        and lo <= f.value <= hi
    ):
        return f.value


def typical(current, c, rows, contexts, addr):
    """Только предыдущие сеансы. Граница серии действует и при возврате старой версии."""
    sw = review.version(current, addr)
    lines = [
        f"Блок {addr} · ПО {sw or 'неизвестно'}",
        review.conditions(c.phase, c.mode),
    ]
    if (
        not current.vehicle_id
        or not current.time
        or not current.protocol
        or not sw
        or not c.phase
        or not c.mode
    ):
        return lines + [
            "Недостаточно данных. Нужны привязка машины, дата, протокол, версия ПО блока, прогрев и режим."
        ]
    known = {}
    for r in rows:
        if (
            same_car(r, current)
            and r.session_id != current.session_id
            and r.time
            and bool(r.time.tzinfo) == bool(current.time.tzinfo)
            and r.time < current.time
        ):
            known[r.session_id] = r
    series = []
    skipped = 0
    for r in sorted(known.values(), key=lambda a: a.time, reverse=True):
        if r.kind != "basic":
            continue
        old = contexts.get(r.session_id, review.Context())
        if (
            (r.protocol and r.protocol != current.protocol)
            or (review.version(r, addr) and review.version(r, addr) != sw)
            or (old.phase and old.phase != c.phase)
            or (old.mode and old.mode != c.mode)
        ):
            lines.append("Серия начата заново после смены условий, протокола или ПО.")
            break
        if not (
            review.eligible(r, current)
            and review.version(r, addr) == sw
            and old.phase
            and old.mode
        ):
            skipped += 1
            continue
        series.append(r)
    lines.append(
        f"Сопоставимых проверок · {len(series)}. Пропущено без достаточных сведений · {skipped}."
    )
    for q, unit in display.UNITS.items():
        samples = [(r, value(r, addr, q)) for r in series]
        valid = [(r, v) for r, v in samples if v is not None]
        count = len(valid)
        line = (
            f"{display.NAMES[q]} · {count} наблюдений, пропусков {len(samples) - count}"
        )
        if valid:
            line += f"\n{valid[-1][0].date} — {valid[0][0].date}"
        if count < MINIMUM:
            lines.append(line + f"\nНедостаточно данных. Минимум — {MINIMUM}.")
            continue
        vals = [v for _, v in valid]
        lo, hi = min(vals), max(vals)
        line += f"\nРазброс {number(lo)}–{number(hi)} {unit} · медиана {number(median(vals))} {unit}"
        v = value(current, addr, q)
        if v is None:
            line += "\nТекущего значения нет."
        else:
            line += f"\nСейчас {number(v)} {unit}"
            if not lo <= v <= hi:
                line += " · за пределами прежнего диапазона"
        lines.append(line)
    return lines


def load_for(item):
    """Один запрос на машину. Пользовательские поля никогда не попадают в экспорт для ИИ."""
    conditions, inspections = {}, {}
    if item.origin != "journal" or not item.vehicle_id or item.source != "usb":
        return conditions, inspections
    with engine_log.open_log() as db:
        if not db:
            return conditions, inspections
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "review_context" in tables:
            for sid, raw in db.execute(
                """SELECT r.sid,r.data FROM review_context r JOIN sessions s
                ON s.id=r.sid AND s.vehicle_id=r.car AND s.started=r.started WHERE r.car=?""",
                (item.vehicle_id,),
            ):
                try:
                    conditions[sid] = review.Context(**json.loads(raw))
                except (TypeError, ValueError, RecursionError):
                    raise UsbError(
                        "Проверьте сохранённые условия. Разбор личной истории недоступен."
                    ) from None
        if "case_inspection" in tables:
            for row in db.execute(
                """SELECT i.sid,i.link,i.finding,i.outcome FROM case_inspection i JOIN sessions s
                ON s.id=i.sid AND s.vehicle_id=i.car AND s.started=i.started WHERE i.car=?""",
                (item.vehicle_id,),
            ):
                inspections[row[0]] = tuple(row[1:])
    return conditions, inspections


@dataclass(frozen=True)
class Case:
    check: object
    context: review.Context
    previous: object = None
    job: object = None
    finding: str = ""
    outcome: str = ""

    @property
    def link(self):
        c = self.context
        return json.dumps(
            [
                c.symptom,
                c.previous,
                c.event,
                c.event_stamp,
                c.phase,
                c.mode,
                c.first_phase,
                c.first_mode,
            ]
        )

    @property
    def complete(self):
        return bool(
            self.previous
            and self.job
            and self.finding
            and self.outcome
            and self.context.symptom
            and self.previous.status == self.check.status == "ok"
        )

    @property
    def title(self):
        name = (
            review.SYMPTOMS[self.context.symptom][0]
            if self.context.symptom
            else "После обслуживания"
        )
        return f"{self.check.date} · {name}"

    @property
    def details(self):
        label = (
            "Осмотр и повтор записаны владельцем"
            if self.complete
            else "Сведения неполные · предположения не подтверждены"
        )
        c = self.context
        lines = [self.title, label, review.conditions(c.phase, c.mode), c.detail]
        for heading, item in (
            ("До работы", self.previous),
            ("Повторная проверка" if self.previous else "Проверка", self.check),
        ):
            if item:
                lines.append(
                    f"{heading} · № {item.session_id} · {item.date} · {item.summary}"
                )
                if item.result:
                    for b in item.result.blocks:
                        lines.append(
                            f"{b.address} · ПО {review.version(item, b.address) or 'неизвестно'} · "
                            + " · ".join(f"{q} {b.get(q).text}" for q in review.GROUP)
                        )
        lines.append("Осмотр · " + (self.finding or "Нет сведений"))
        lines.append(
            "Работа · "
            + (
                date.fromisoformat(self.job.day).strftime("%d.%m.%Y")
                + " · "
                + self.job.name
                if self.job
                else "Связь с работой не подтверждена"
            )
        )
        lines.append("После работы · " + (self.outcome or "Нет сведений"))
        return "\n".join(lines)


def cases(current, rows, contexts, jobs, inspections):
    result = []
    items = {r.session_id: r for r in rows if same_car(r, current)}
    for sid, r in items.items():
        c = contexts.get(sid)
        if not c or not (c.symptom or c.goal == "repair"):
            continue
        prior = items.get(c.previous)
        if not review.eligible(prior, r):
            prior = None
        job = jobs.get(c.event)
        if (
            not prior
            or not job
            or not c.event_stamp
            or c.event_stamp != review.event_stamp(job)
            or not prior.started[:10] <= job.day <= r.started[:10]
        ):
            job = None
        case = Case(r, c, prior, job)
        link, finding, outcome = inspections.get(sid, ("", "", ""))
        if case.link == link:
            case = Case(r, c, prior, job, finding, outcome)
        result.append(case)
    return sorted(result, key=lambda a: a.check.started, reverse=True)


def save(case, finding, outcome):
    item = case.check
    if not (
        item.origin == "journal"
        and item.source == "usb"
        and item.vehicle_id
        and case.job
        and case.previous
    ):
        raise UsbError("Сохраните связь с работой и двумя проверками этой машины.")
    finding = clean(finding, 300)
    outcome = clean(outcome, 300)
    if not finding or not outcome:
        raise UsbError("Заполните результат осмотра и повторной проверки.")
    with engine_log.open_log(write=True, modern=True) as db:
        row = db.execute(
            """SELECT r.data,j.data FROM review_context r
            JOIN sessions s ON s.id=r.sid AND s.vehicle_id=r.car AND s.started=r.started
            JOIN sessions p ON p.vehicle_id=r.car AND p.id=? AND p.started=?
            JOIN care_jobs j ON j.vehicle=r.car AND j.id=?
            WHERE r.sid=? AND r.car=? AND r.started=?""",
            (
                case.previous.session_id,
                case.previous.started,
                case.context.event,
                item.session_id,
                item.vehicle_id,
                item.started,
            ),
        ).fetchone()
        from .service import Job

        try:
            valid = (
                row
                and review.Context(**json.loads(row[0])) == case.context
                and Job(**json.loads(row[1])) == case.job
            )
        except (TypeError, ValueError, RecursionError):
            valid = False
        if not valid:
            raise UsbError("Проверка или работа изменилась. Откройте её заново.")
        db.execute("""CREATE TABLE IF NOT EXISTS case_inspection(
            sid INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
            car INTEGER NOT NULL, started TEXT NOT NULL, link TEXT NOT NULL,
            finding TEXT NOT NULL, outcome TEXT NOT NULL)""")
        db.execute(
            "INSERT OR REPLACE INTO case_inspection VALUES(?,?,?,?,?,?)",
            (
                item.session_id,
                item.vehicle_id,
                item.started,
                case.link,
                finding,
                outcome,
            ),
        )
