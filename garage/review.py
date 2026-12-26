"""Разбор уже полученных ответов. Модель не знает об интерфейсе или адаптере."""

from dataclasses import dataclass, field
import re
from . import readiness, series
from .results import GROUPS, Field, STATES
from .usb import UsbError

GOALS = {
    "quick": "Быстрая проверка",
    "symptom": "Есть симптом",
    "trip": "Перед поездкой",
    "winter": "Перед зимой",
    "repair": "После ремонта",
}
SYMPTOMS = {
    "lamp": (
        "Горит Check Engine",
        "Когда заметили лампу?",
        "При запуске",
        "Позже в пути",
        "Горела раньше",
        "Мигала",
    ),
    "start": (
        "Трудный запуск",
        "Когда трудно запустить?",
        "На холодную",
        "После прогрева",
    ),
    "idle": (
        "Нестабильный холостой ход",
        "Когда заметили?",
        "После запуска",
        "После прогрева",
    ),
    "fuel": (
        "Вырос расход",
        "Что изменилось?",
        "Короткие поездки",
        "Больше пробок",
        "Нагрузка",
        "Маршрут тот же",
    ),
    "power": (
        "Пропадает тяга",
        "Когда заметили?",
        "При разгоне",
        "На подъёме",
        "На ровной дороге",
    ),
    "shake": ("Вибрация", "Где появилась?", "На месте", "В движении", "После запуска"),
}
PHASE = {
    "": "Температура неизвестна",
    "cold": "Холодный двигатель",
    "warm": "Прогретый двигатель",
}
MODE = {
    "": "Режим неизвестен",
    "idle": "Холостой ход",
    "start": "Запуск",
    "under_load": "Под нагрузкой",
    "moving": "В движении",
    "off": "Двигатель выключен",
}
QUESTIONS = ("Что изменилось?", "Каких данных не хватает?", "Что сообщить сервису?")
GROUP = {"03": "сохранённым", "07": "ожидающим", "0A": "постоянным"}
NEED_CONDITIONS = "Уточните прогрев и режим двигателя в обеих записях"
DIFFERENT_CONDITIONS = "Условия отличаются. Сверьте прогрев и режим двигателя"
G32 = "Условия отличаются. Первую запись сделали на холодном двигателе, вторую на прогретом. По этим данным нельзя оценить результат ремонта"
CHANNELS = {
    "start": (12, 5, 66, 31),
    "idle": (12, 5),
    "fuel": (3, 4, 6, 7, 16),
    "power": (12, 4, 17, 11, 13, 16),
    "shake": (12,),
    "lamp": (1,),
}
NEXT = {
    "start": "Уточните, есть ли запись самого запуска с отметкой.",
    "idle": "Покажите сервису участок записи и укажите режим двигателя.",
    "fuel": "Сопоставьте маршрут, условия и заправки за одинаковый период.",
    "power": "Укажите сервису время потери тяги в уже сделанной записи.",
    "shake": "Покажите специалисту время появления вибрации и режим.",
    "lamp": "Сверьте время наблюдения с ответами блоков и стоп-кадром.",
}


def event_stamp(job):
    from hashlib import sha256

    if not job:
        return ""
    return sha256(repr((job.day, job.name, job.km, job.category)).encode()).hexdigest()


def private(value):
    return re.sub(
        r"(?i)(?:[0-9a-f]{2}[\s:-]+){16,}[0-9a-f]{2}|[a-z0-9]{17,}|(?:\b(?:vin|вин|ключ|key|token|hash|отпечаток)\b[\s:=]+)[\w./+-]+",
        "…",
        str(value),
    )


@dataclass(frozen=True)
class Context:
    goal: str = "quick"
    phase: str = ""
    mode: str = ""
    symptom: str = ""
    detail: str = "Не знаю"
    previous: int | str | None = None
    first_phase: str = ""
    first_mode: str = ""
    event: int | str | None = None
    manual: bool = False
    trace: int | str | None = None
    mark: float | None = None
    left: float = 0
    right: float = 610
    recorded: str = ""
    event_stamp: str = ""

    def __post_init__(self):
        if not (
            self.goal in GOALS
            and self.phase in PHASE
            and self.first_phase in PHASE
            and self.mode in MODE
            and self.first_mode in MODE
            and self.symptom in ("", *SYMPTOMS)
            and self.detail in ("Не знаю", *SYMPTOMS.get(self.symptom, ())[2:])
            and 0 <= self.left <= self.right <= 610
            and (self.mark is None or self.left <= self.mark <= self.right)
            and type(self.manual) is bool
            and all(
                type(v) in (str, int, type(None))
                for v in (self.trace, self.previous, self.event)
            )
            and isinstance(self.recorded, str)
            and isinstance(self.event_stamp, str)
        ):
            raise ValueError("Проверьте условия и границы участка.")


@dataclass(frozen=True)
class Observation:
    vehicle_id: int | str | None
    source: str
    address: str
    software: str | None
    phase: str | None
    condition: str | None
    group: str
    outcome: str
    codes: tuple | None
    session_id: int | str


@dataclass(frozen=True)
class Delta:
    reason: str = ""
    added: tuple = ()
    repeated: tuple = ()
    not_seen: tuple = ()

    @property
    def comparable(self):
        return not self.reason


def compare(a, b):
    if not a.vehicle_id or a.vehicle_id != b.vehicle_id:
        return Delta("Нет подтверждённой связи с одной машиной")
    if (
        not a.source
        or a.source != b.source
        or not a.session_id
        or a.session_id == b.session_id
    ):
        return Delta("Нужны две разные записи одного источника")
    if (
        not a.address
        or a.address != b.address
        or a.group not in GROUPS
        or a.group != b.group
    ):
        return Delta("Разные адреса или группы кодов")
    if a.software and b.software and a.software != b.software:
        return Delta("Разные версии ПО блока")
    if not a.phase or not a.condition or not b.phase or not b.condition:
        return Delta(NEED_CONDITIONS)
    if (a.phase, b.phase) == ("cold", "warm"):
        return Delta(G32)
    if a.phase != b.phase or a.condition != b.condition:
        return Delta(DIFFERENT_CONDITIONS)
    for x in (a, b):
        if x.outcome != "ok" or x.codes is None:
            return Delta(
                "Нет достоверного ответа · "
                + STATES.get(x.outcome, "Группа не прочитана")
            )
    left, right = set(a.codes), set(b.codes)
    return Delta(
        "",
        tuple(sorted(right - left)),
        tuple(sorted(left & right)),
        tuple(sorted(left - right)),
    )


def eligible(a, b):
    return bool(
        a
        and b
        and a.session_id != b.session_id
        and a.vehicle_id
        and a.vehicle_id == b.vehicle_id
        and a.origin == b.origin
        and a.source == b.source
        and a.source == {"demo": "fixture", "journal": "usb"}.get(a.origin)
        and a.protocol
        and a.protocol == b.protocol
        and a.time
        and b.time
        and bool(a.time.tzinfo) == bool(b.time.tzinfo)
        and a.time < b.time
        and all(
            r.result and r.result.source == r.source and r.result.protocol == r.protocol
            for r in (a, b)
        )
    )


def version(record, addr):
    return dict(record.versions).get(addr)


def observation(r, addr, q, phase, mode):
    block = next((x for x in r.result.blocks if x.address == addr), None)
    f = block.get(q) if block else Field("missing")
    valid = f.status == "empty" or (f.status == "ok" and isinstance(f.value, tuple))
    return Observation(
        r.vehicle_id,
        r.source,
        addr,
        version(r, addr),
        phase,
        mode,
        q,
        "ok" if valid else f.status,
        (f.value or ()) if valid else None,
        r.session_id,
    )


def conditions(phase, mode):
    return PHASE[phase] + " · " + MODE[mode]


def group_rows(r):
    return "\n".join(
        b.address
        + " · ПО "
        + (version(r, b.address) or "неизвестно")
        + "\n"
        + "  ·  ".join(q + " " + b.get(q).text for q in GROUPS)
        for b in r.result.blocks
    )


def at_mark(points, pid, mark):
    if not points or mark < points[0][0] or mark > points[-1][0]:
        return "В момент отметки данных нет"
    before = max((p for p in points if p[0] <= mark), key=lambda p: p[0])
    after = min((p for p in points if p[0] >= mark), key=lambda p: p[0])
    if before[1] is None or after[1] is None:
        return "В момент отметки данных нет"
    t, v = min((before, after), key=lambda p: abs(p[0] - mark))
    text = (
        series.state_text(pid, v)
        if pid in series.STATES
        else f"{v:g} " + series.UNITS[series.PIDS.index(pid)]
    )
    return f"Ближайшее измерение · {t:g} с · {text}"


@dataclass
class Review:
    title: str
    source: str
    owner: str
    step: str
    facts: list = field(default_factory=list)
    gaps: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    limits: list = field(default_factory=list)
    reference: list = field(default_factory=list)
    technical: list = field(default_factory=list)
    previous: str = ""
    current: str = ""
    reason: str = ""
    reminders: list = field(default_factory=list)

    @property
    def heading(self):
        if self.gaps:
            return "Проверка неполная. " + self.gaps[0]
        if self.reason:
            return self.reason
        return self.facts[0] if self.facts else "Нет подтверждённых наблюдений"

    @property
    def action(self):
        if self.gaps:
            return "Посмотреть, что не прочитано"
        if self.reason:
            return "Выбрать сопоставимую запись"
        return self.step

    def text(self, shop=False, question="", extra=()):
        lines = [self.heading, self.source, self.title, self.owner]
        if question == QUESTIONS[0]:
            lines.extend(
                self.changes
                or [
                    self.reason
                    or "Выберите более раннюю проверку той же машины и укажите условия обеих записей."
                ]
            )
        elif question == QUESTIONS[1]:
            lines.extend(
                self.gaps + self.limits
                or ["Пробелов в проверенных группах не обнаружено."]
            )
        else:
            lines += (
                self.gaps + self.facts + self.limits + self.changes + self.reference
            )
            if self.previous:
                lines += ["Изменения с выбранной проверки", self.previous, self.current]
            if shop or question == QUESTIONS[2]:
                lines += [self.previous, self.current, *self.technical]
        lines.extend([self.reason, self.action, self.step, *extra])
        return private("\n".join(dict.fromkeys(x for x in lines if x)))


def changes(out, a, b, c):
    if not eligible(a, b):
        out.reason = "Выберите более раннюю запись той же машины, источника и протокола"
        return
    out.previous = (
        "Раньше · "
        + a.display_date
        + "\n"
        + conditions(c.first_phase, c.first_mode)
        + "\n"
        + group_rows(a)
    )
    for addr in dict.fromkeys(x.address for r in (a, b) for x in r.result.blocks):
        for q in GROUP:
            x = observation(a, addr, q, c.first_phase, c.first_mode)
            y = observation(b, addr, q, c.phase, c.mode)
            d = compare(x, y)
            prefix = f"{addr}/{q} · "
            if not d.comparable:
                out.reason = out.reason or d.reason
                # Общее ограничение указываем один раз. Пробелы отдельных ответов
                # сохраняют адрес и группу, чтобы не потерять источник ошибки.
                if d.reason not in (G32, NEED_CONDITIONS, DIFFERENT_CONDITIONS):
                    out.changes.append(prefix + d.reason)
                elif d.reason != out.reason and d.reason not in out.limits:
                    out.limits.append(d.reason)
                continue
            for code in d.added:
                out.changes.append(
                    prefix + code + " · Появился относительно выбранной проверки"
                )
            for code in d.repeated:
                out.changes.append(prefix + code + " · Получен повторно")
            for code in d.not_seen:
                out.changes.append(prefix + f"При повторном чтении {code} не получен")
            if not x.codes and not y.codes:
                out.changes.append(prefix + "Оба ответа без кодов")
    out.limits.append("Отсутствие повторного кода не доказывает устранение причины.")


def signals(out, r, c, sym, doc, caption):
    if sym == "start" and (doc is None or c.mark is None):
        out.limits.append(
            "Запуск не попал в запись или его момент не отмечен. Поздние показания не описывают запуск."
        )
    if sym in ("power", "shake") and c.mark is None:
        out.limits.append(
            "Время события не выбрано. Укажите существующую отметку в записи."
        )
    if sym == "shake":
        out.limits.append(
            "Вибрация не измерялась. Коды относятся к опросу, точное время их появления неизвестно."
        )
    if sym == "idle":
        out.limits.append("Нулевая скорость сама по себе не подтверждает холостой ход.")
    if sym == "fuel":
        out.limits.append(
            "Для оценки расхода нужны сопоставимые маршруты и объём израсходованного топлива."
        )
    if sym != "lamp" and doc is None:
        out.limits.append(
            "Нет выбранного участка мониторинга. Доступны только отдельные ответы."
        )
    if doc is not None:
        series.check_trace(doc)
        if (
            r.source != doc["source"]
            or r.protocol != doc["protocol"]
            or (c.mark is not None and c.mark not in doc["marks"])
        ):
            raise UsbError("Показания или отметка не соответствуют записи.")
        points = [p for p in doc["points"] if c.left <= p["t"] <= c.right]
        out.facts.append(
            "Мониторинг · "
            + caption
            + (f" · Отметка владельца {c.mark:g} с" if c.mark is not None else "")
        )
    for b in r.result.blocks:
        for pid in CHANNELS[sym]:
            addr = b.address
            code = f"01{pid:02X}"
            label = addr + " · " + series.NAMES[series.PIDS.index(pid)] + " · "
            if sym == "lamp" and b.get(code).status == "ok":
                continue
            data = (
                [
                    (p["t"], p["values"][addr])
                    for p in points
                    if p["pid"] == pid and addr in p["values"]
                ]
                if doc is not None
                else []
            )
            if data:
                low, h = data[0][0], data[-1][0]
                out.facts.append(
                    label
                    + f"{low:g}–{h:g} с ({h - low:g} с) · "
                    + series.describe(data, pid)
                )
                if c.mark is not None:
                    out.facts.append(label + at_mark(data, pid, c.mark))
            elif b.get(code).status == "ok":
                out.facts.append(label + b.get(code).text + " · при опросе блока")
            else:
                out.limits.append(
                    label + ("нет точек на участке" if doc else b.get(code).text)
                )


def analyse(r, c=Context(), before=None, doc=None, caption="", reminders=()):
    if not r.result or not r.result.blocks:
        raise UsbError("Для разбора нужна запись с ответами блоков.")
    source = (
        "Учебные данные"
        if r.origin == "demo"
        else "Журнал USB"
        if r.origin == "journal"
        else "Открытая запись"
    )
    out = Review(
        GOALS[c.goal],
        source + " · " + r.display_date + " · " + r.name,
        "Условия со слов владельца · " + conditions(c.phase, c.mode),
        "Сверьте ответы блоков и условия проверки.",
    )
    out.technical.append(
        "Разбор 3.4 · протокол "
        + str(r.protocol or "неизвестен")
        + " · каталог "
        + (r.catalog or "неизвестен")
    )
    out.current = (
        "Сейчас · "
        + r.display_date
        + "\n"
        + conditions(c.phase, c.mode)
        + "\n"
        + group_rows(r)
    )
    count = 0
    codes = []
    for b in r.result.blocks:
        for q, title in GROUP.items():
            f = b.get(q)
            if f.status in ("ok", "empty"):
                count += 1
                codes.extend(b.address + "/" + q + " · " + v for v in f.value or ())
            else:
                out.gaps.append(
                    f"Блок {b.address} не ответил по {title} кодам"
                    if f.status == "missing"
                    else f"{b.address}/{q} · {f.text}"
                )
        test = b.get("0101")
        if test.status == "ok" and isinstance(test.value, readiness.Readiness):
            out.facts.append(b.address + " · " + test.value.summary)
            for name, state in test.value.tests:
                if state == readiness.PENDING:
                    out.limits.append(
                        f"{b.address} · Самопроверка «{name}» ещё не завершена. Это не код неисправности."
                    )
        else:
            out.limits.append(f"{b.address} · Лампа и самотесты · {test.text}")
        for issue in b.issues:
            out.reference.append(
                f"Справочник · {issue.code} · {issue.title} · {issue.reference}"
            )
            if issue.freeze:
                out.facts.append(
                    f"{b.address} · Стоп-кадр {issue.code} · {issue.freeze}"
                )
        if (
            c.goal in ("symptom", "repair")
            and c.symptom == "lamp"
            and not any(i.freeze for i in b.issues)
        ):
            out.limits.append(
                b.address + " · Нет связанного стоп-кадра · " + b.cause.text
            )
    if r.status != "ok" and not out.gaps:
        out.gaps.append(
            STATES.get(r.result.failure or r.status, "Получены не все ответы")
        )
    if count:
        out.facts.insert(
            0,
            "В полученных группах кодов нет"
            if not codes
            else "Получены коды · " + " / ".join(codes),
        )
    out.facts.append(f"Прочитано групп кодов · {count} из {3 * len(r.result.blocks)}")
    if r.kind == "monitor":
        out.gaps = ["Группы кодов в режиме мониторинга не запрашивались"] + [
            g for g in out.gaps if "Не проверено" not in g
        ]
    if c.goal in ("trip", "winter"):
        out.reminders.extend(reminders)
        out.limits.append(
            "Опрос OBD-II не проверяет состояние тормозов, шин и остальных механических систем."
        )
        if c.manual:
            out.owner += "\nОтмечено владельцем · выполнен внешний осмотр"
        if c.goal == "winter":
            out.limits.append(
                "Остаточная ёмкость АКБ и свойства жидкостей не определялись."
            )
    sym = (
        "start"
        if c.goal == "winter"
        else c.symptom
        if c.goal in ("symptom", "repair")
        else ""
    )
    if sym:
        if c.goal != "winter":
            out.owner += (
                "\nСо слов владельца · "
                + SYMPTOMS[sym][0]
                + " · "
                + c.detail
                + (" · записано " + c.recorded if c.recorded else "")
            )
        if doc is not None and r.kind != "monitor":
            out.limits.append(
                "Участок выбран вручную. Время опроса кодов и время отметки могут различаться."
            )
        signals(out, r, c, sym, doc, caption)
        out.step = (
            NEXT[sym]
            if doc or sym == "lamp"
            else "Сообщите сервису, когда возникла жалоба и каких измерений нет."
        )
    if before:
        changes(out, before, r, c)
    elif c.goal == "repair" or c.previous:
        out.reason = "Выберите более раннюю проверку той же машины и укажите условия."
    return out
