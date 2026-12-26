"""Чтение заявленных параметров по адресам. Время каждой точки отсчитывается от начала опроса."""

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import fmean
from threading import Lock
from time import monotonic, sleep

from . import adapter_check as observation
from . import readiness
from .history import clean
from .json_file import check_local, read_json
from .obd import _frame, _isotp, _require
from .pids import lines
from .usb import UsbError, _check_cancel, _response

DEFAULT = (12, 5, 13, 66, 6, 7, 4, 15)
PIDS = DEFAULT + (11, 17, 16, 31, 3, 1)
STATES = (1, 3)
UNITS = (
    "об/мин",
    "°C",
    "км/ч",
    "В",
    "%",
    "%",
    "%",
    "°C",
    "кПа",
    "%",
    "г/с",
    "с",
    "",
    "",
)
NAMES = (
    "Обороты",
    "Температура ОЖ",
    "Скорость",
    "Напряжение ЭБУ",
    "Краткая коррекция",
    "Длительная коррекция",
    "Нагрузка",
    "Воздух на впуске",
    "Давление во впуске",
    "Положение дросселя",
    "Расход воздуха",
    "Время с запуска",
    "Топливная система",
    "Лампа и самотесты",
)
_WIRE = {pid: f"01{pid:02X}\r".encode("ascii") for pid in PIDS}


def decode(pid, protocol, reply, expected):
    _require(
        type(pid) is int
        and pid in PIDS
        and expected
        and isinstance(reply, list)
        and 1 <= len(reply) <= 32
    )
    values = {}
    if reply != ["NO DATA"]:
        for line in reply:
            address, data = _frame(line, protocol)
            _require(address in expected and address not in values)
            if protocol in ("6", "7", "8", "9"):
                data = _isotp([data])
            _require(
                len(data) == (6 if pid == 1 else 4 if pid in (12, 66, 3, 16, 31) else 3)
                and data[:2] == bytes((65, pid))
            )
            n = int.from_bytes(data[2:], "big")
            if pid == 12:
                n /= 4
            elif pid == 66:
                n /= 1000
            elif pid in (5, 15):
                n -= 40
            elif pid in (6, 7):
                n = (n - 128) * 100 / 128
            elif pid == 16:
                n /= 100
            elif pid == 3:
                readiness.fuel(n)
            elif pid in (4, 17):
                n = n * 100 / 255
            values[address] = n
    return {a: values.get(a) for a in sorted(expected)}


def state_text(pid, value):
    if value is None:
        return "Нет данных"
    return readiness.decode(value).summary if pid == 1 else readiness.fuel(value)


def selected(pids):
    if pids is None:
        return DEFAULT
    if (
        not isinstance(pids, (tuple, list))
        or not pids
        or any(type(pid) is not int or pid not in PIDS for pid in pids)
    ):
        raise UsbError("Выберите хотя бы один разрешённый параметр.")
    return tuple(pid for pid in (1, *PIDS[:-1]) if pid in pids)


def plan(pages, requested):
    """Для общей шины один запрос, результат раздельный по каждому заявившему адресу."""
    choices = {}
    for pid in selected(requested):
        addresses = {
            page.address for page in pages if page.address and pid in page.pids
        }
        if addresses:
            choices[pid] = addresses
    return choices


def sample(device, protocol, cancel, pid, addresses, *, monitoring=False):
    _require(type(pid) is int and pid in _WIRE and addresses)
    wire = _WIRE[pid]
    _check_cancel(cancel)
    observation.begin(f"01{pid:02X}", sample=monitoring, addresses=addresses)
    if device.write(wire) != len(wire):
        raise UsbError("Передача прервана.")
    reply = lines(
        f"01{pid:02X}", _response(device, cancel, 3, 2048), allow_no_data=True
    )
    values = decode(pid, protocol, reply, addresses)
    missing = any(v is None for v in values.values())
    observation.accepted(
        status="nodata" if reply == ["NO DATA"] else "partial" if missing else "ok",
        blocks={a: "missing" if v is None else "ok" for a, v in values.items()},
    )
    return dict(pid=pid, raw=reply, values=values)


class Capture:
    """Обработчик кнопки не читает порт и не обращается к SQLite."""

    def __init__(self):
        self.lock = Lock()
        self.start = None
        self.marks = []
        self.points = []

    def snapshot(self):
        """Срез готовых ответов. После добавления точка больше не изменяется."""
        with self.lock:
            now = monotonic() - self.start if self.start is not None else None
            return tuple(self.points), tuple(self.marks), now

    def mark(self):
        with self.lock:
            if self.start is None or len(self.marks) >= 256:
                return False
            self.marks.append(round(monotonic() - self.start, 6))
            return True


def acquire(device, session, cancel):
    capture = session.capture or Capture()
    with capture.lock:
        capture.marks.clear()
        capture.points.clear()
        start = capture.start = monotonic()
    try:
        _acquire(device, session, cancel, start)
    finally:
        with capture.lock:
            capture.start = None
            session.marks = list(capture.marks)


def _acquire(device, session, cancel, start):
    choices = plan(session.pages, session.requested)
    if not choices:
        raise UsbError("Блоки не заявили выбранных параметров.")
    session.announce(
        "Записываем показания · "
        + " · ".join(
            f"{a} — "
            + ", ".join(NAMES[PIDS.index(pid)] for pid in choices if a in choices[pid])
            for a in sorted(set.union(*choices.values()))
        )
    )
    for cycle in range(2400):
        for pid, addresses in choices.items():
            if pid == 1 and cycle:
                continue
            _check_cancel(cancel)
            if monotonic() - start >= session.duration or len(session.trace) >= 2400:
                return
            item = sample(
                device, session.protocol, cancel, pid, addresses, monitoring=True
            )
            at = round(monotonic() - start, 6)
            point = dict(t=at, **item)
            session.trace.append(point)
            if session.capture is not None:
                with session.capture.lock:
                    session.capture.points.append(point)
            i = PIDS.index(pid)
            lines = []
            for addr, value in item["values"].items():
                label = (
                    "Нет ответа"
                    if value is None
                    else state_text(pid, value)
                    if pid in STATES
                    else f"{value:.5g} {UNITS[i]}".replace(".", ",")
                )
                lines.append(f"{addr} · {NAMES[i]} · {label}")
            session.announce(
                f"Запись · {int(at)} из {session.duration} с\n" + "\n".join(lines)
            )
            observation.waiting()
            if cancel is None:
                sleep(0.25)
            elif cancel.wait(0.25):
                _check_cancel(cancel)
            observation.waiting(done=True)
        if choices.keys() == {1}:
            return


def measured(trace, protocol, address, pid):
    points = []
    for item in trace:
        if item["pid"] == pid and address in item["values"]:
            answer = decode(pid, protocol, item["raw"], set(item["values"]))
            points.append((item["t"], answer[address]))
    return points


def rate(points):
    times = [t for t, v in points if v is not None]
    return (
        (len(times) - 1) / (times[-1] - times[0])
        if len(times) > 1 and times[-1] > times[0]
        else None
    )


def stats(values):
    actual = [v for v in values if v is not None]
    return (
        *((min(actual), fmean(actual), max(actual)) if actual else (None, None, None)),
        len(values) - len(actual),
    )


@dataclass
class Clip:
    kind: str
    text: str
    at: int
    start: int
    end: int
    pending: bool = False


@dataclass
class Timeline:
    position: int = 300
    limit: int = 600
    live: bool = False
    running: bool = False
    start: int | None = None
    clips: list = field(default_factory=list)
    span: int = 600
    second: int | None = None
    speed: int = 1
    selection: tuple[int, int] | None = None
    anchor: int | None = None
    remainder_ms: int = 0

    def mark(self, text="", point=False):
        at = self.position
        clip = Clip(
            "Снимок" if point else "Событие",
            clean(text, 240, multiline=True),
            at,
            at if point else max(0, at - 30),
            at if point else min(self.limit, at + 30),
            not point and self.live and self.limit < min(600, at + 30),
        )
        self.clips.append(clip)
        return clip

    def advance(self, elapsed_ms=1000):
        """Переводим реальное время в секунды записи, включая неполный шаг."""
        rate = 1 if self.live else self.speed
        seconds, self.remainder_ms = divmod(self.remainder_ms + elapsed_ms * rate, 1000)
        self.position = min(600, self.position + seconds)
        if self.live:
            self.limit = self.position
            for clip in self.clips:
                if clip.pending:
                    clip.end = min(self.limit, clip.at + 30)
                    clip.pending = clip.end < clip.at + 30 and self.limit < 600
        if self.position == 600:
            self.finish()

    def finish(self):
        self.running = False
        self.remainder_ms = 0
        if self.start is not None:
            self.clips.append(Clip("Запись", "", self.start, self.start, self.position))
            self.start = None
        for clip in self.clips:
            clip.pending = False

    def seek(self, t):
        if self.start is not None or self.live:
            raise UsbError(
                "Для перемотки завершите запись и переключитесь на просмотр."
            )
        self.position = max(0, min(self.limit, int(t)))
        self.remainder_ms = 0

    def flow(self):
        self.finish()
        self.selection = None
        self.anchor = None
        self.live = not self.live
        self.running = self.live
        self.limit = self.position = 0 if self.live else 600
        self.speed = 1


def series_doc(rows, clip=None, limit=600):
    start, end = (clip.start, clip.end) if clip else (0, limit)
    return dict(
        format="garage.series.v1",
        source="fixture",
        start=start,
        end=end,
        note=clip.text if clip else "",
        at=clip.at if clip else start,
        points=[[i, *rows[i]] for i in range(start, end + 1)],
    )


def validate(doc):
    if (
        not isinstance(doc, dict)
        or set(doc) != {"format", "source", "start", "end", "at", "note", "points"}
        or doc["format"] != "garage.series.v1"
        or doc["source"] != "fixture"
        or any(type(doc[k]) is not int for k in ("at", "start", "end"))
        or not 0 <= doc["start"] <= doc["at"] <= doc["end"] <= 600
        or not isinstance(doc["points"], list)
        or len(doc["points"]) != doc["end"] - doc["start"] + 1
    ):
        raise UsbError("Неверная учебная серия.")
    clean(doc["note"], 240, multiline=True)
    for t, p in enumerate(doc["points"], doc["start"]):
        if (
            not isinstance(p, list)
            or len(p) != 9
            or type(p[0]) is not int
            or p[0] != t
            or any(
                v is not None
                and (type(v) not in (int, float) or not -100 <= v <= 20000)
                for v in p[1:]
            )
        ):
            raise UsbError("Повреждённая точка ряда.")
    return doc


def trace_document(protocol, trace, marks=()):
    return dict(
        format="garage.trace.v1",
        source="usb",
        protocol=protocol,
        points=trace,
        marks=list(marks),
    )


def check_trace(doc):
    _require(
        isinstance(doc, dict)
        and set(doc) == {"format", "source", "protocol", "points", "marks"}
        and (doc["format"], doc["source"])
        in (("garage.trace.v1", "usb"), ("garage.trace.demo.v1", "fixture"))
    )
    protocol = doc["protocol"]
    _require(protocol in ("3", "4", "5", "6", "7", "8", "9"))
    pattern = (
        r"7E[89A-F]"
        if protocol in ("6", "8")
        else r"18DAF1[0-9A-F]{2}"
        if protocol in ("7", "9")
        else r"[0-9A-F]{2}"
    )
    _require(isinstance(doc["points"], list) and 1 <= len(doc["points"]) <= 2400)
    _require(
        isinstance(doc["marks"], list)
        and len(doc["marks"]) <= 256
        and all(type(t) in (float, int) and 0 <= t <= 610 for t in doc["marks"])
    )
    last = -1
    addresses = {}
    for p in doc["points"]:
        _require(isinstance(p, dict) and set(p) == {"t", "pid", "raw", "values"})
        _require(type(p["t"]) in (int, float) and last < p["t"] <= 610 and p["t"] >= 0)
        last = p["t"]
        _require(type(p["pid"]) is int and p["pid"] in PIDS)
        _require(isinstance(p["raw"], list) and 1 <= len(p["raw"]) <= 32)
        values = p["values"]
        _require(
            isinstance(values, dict)
            and 1 <= len(values) <= 32
            and all(
                isinstance(a, str)
                and re.fullmatch(pattern, a)
                and (
                    v is None
                    or type(v) is int
                    or (type(v) is float and p["pid"] not in STATES)
                )
                for a, v in values.items()
            )
        )
        _require(p["pid"] != 1 or 1 not in addresses)
        _require(addresses.setdefault(p["pid"], set(values)) == set(values))
        _require(decode(p["pid"], protocol, p["raw"], set(values)) == values)
    return doc


def segment(doc, left, right):
    _require(0 <= left <= right <= 610, "Проверьте границы участка.")
    points = [p for p in doc["points"] if left <= p["t"] <= right]
    _require(points, "В этом интервале нет показаний.")
    return dict(
        doc, points=points, marks=[m for m in doc["marks"] if left <= m <= right]
    )


def describe(points, pid):
    actual = [v for t, v in points if v is not None]
    hz = rate(points)
    head = f"Получено {len(actual)} из {len(points)} · Пропусков {len(points) - len(actual)}"
    head += f" · {hz:.3g} Гц".replace(".", ",") if hz else " · Частота неизвестна"
    if not actual:
        return head + " · Нет показаний"
    if pid in STATES:
        return head + " · Последний ответ · " + state_text(pid, actual[-1])
    low, avg, high, _ = stats(actual)
    unit = UNITS[PIDS.index(pid)]
    low, avg, high = (f"{n:.5g}".replace(".", ",") for n in (low, avg, high))
    return head + f" · Мин. {low} · Сред. {avg} · Макс. {high} {unit}"


def cut(doc, at):
    points = [p for p in doc["points"] if at - 30 <= p["t"] <= at + 30]
    _require(points, "В этом интервале нет показаний.")
    return dict(doc, points=points, marks=[at])


def save_trace(path, doc):
    check_local(path)
    check_trace(doc)
    csv_mode = path.suffix.lower() == ".csv"
    with path.open(
        "x", encoding="utf-8-sig" if csv_mode else "utf-8", newline=""
    ) as out:
        if csv_mode:
            writer = csv.writer(out, delimiter=";")
            writer.writerow(
                [
                    "USB · с" if doc["source"] == "usb" else "Учебные данные · с",
                    "Адрес",
                    "PID",
                    "Параметр",
                    "Единицы",
                    "Значение",
                ]
            )
            for p in doc["points"]:
                i = PIDS.index(p["pid"])
                for address, value in p["values"].items():
                    writer.writerow(
                        [
                            p["t"],
                            address,
                            f"{p['pid']:02X}",
                            NAMES[i],
                            UNITS[i],
                            state_text(p["pid"], value)
                            if value is not None and p["pid"] in STATES
                            else value,
                        ]
                    )
            for at in doc["marks"]:
                writer.writerow([at, "", "", "Заметил проблему", "", ""])
        else:
            json.dump(doc, out, allow_nan=False)
    if not csv_mode and check_trace(read_json(path, max_bytes=6_000_000)) != doc:
        raise UsbError("Не удалось проверить сохранённые показания.")


def save(path, doc):
    validate(doc)
    path = Path(path)
    check_local(path)
    with path.open(
        "x",
        encoding="utf-8-sig" if path.suffix.lower() == ".csv" else "utf-8",
        newline="",
    ) as out:
        if path.suffix.lower() == ".csv":
            writer = csv.writer(out, delimiter=";")
            writer.writerow(
                ["Учебные данные · с", *(f"{n}, {u}" for n, u in zip(NAMES[:8], UNITS))]
            )
            writer.writerows(doc["points"])
        else:
            json.dump(doc, out, ensure_ascii=False, allow_nan=False)
    if (
        path.suffix.lower() != ".csv"
        and validate(read_json(path, max_bytes=512000)) != doc
    ):
        raise UsbError("Повторная проверка не пройдена.")
