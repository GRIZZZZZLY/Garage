"""Виртуальный канал мастера. Здесь нет доступа к устройствам и журналу USB."""

from dataclasses import dataclass, replace
from itertools import count
from datetime import datetime, timedelta
from garage.history import Card, Check, validate_card, clean, compatible, differences
from garage.usb import UsbError
from garage.service import Book
from garage.usb import _identify
from garage.transports import ModelChannel
from .demo_data import fixture, measurements, EXAMPLES
from .overview_data import scenario, number

METHODS = {"usb": "USB", "spp": "Bluetooth Classic", "ble": "Bluetooth LE"}
PORTS = {"COM12": "COM12 · ELM327", "COM8": "COM8 · не отвечает"}
RATES = (38400, 115200, 9600)
CASES = {
    "log": ("Logan · два кода", "P0301 сохранён, P0133 ожидает подтверждения.", "diag"),
    "ok": ("Kalina · без кодов", "Блоки ответили. Три группы кодов пусты.", "ok"),
    "repair": (
        "Logan · после ремонта",
        "Повторная проверка без ранее отмеченных кодов.",
        "tool",
    ),
    "fresh": (
        "Новый VIN",
        "Назовите машину, чтобы узнавать её в следующий раз.",
        "car",
    ),
    "missing": (
        "VIN недоступен",
        "Прочитать показатели без привязки к машине.",
        "link",
    ),
    "conflict": ("Разные VIN", "Блоки передали противоречивые сведения.", "warn"),
    "partial": ("Связь прервалась", "Получена только часть ответов.", "pulse"),
    "noecu": ("Нет ответа от ЭБУ", "Адаптер доступен, машина не отвечает.", "chip"),
    "absent": (
        "Адаптер не найден",
        "Проверить действия при отсутствии устройства.",
        "plug",
    ),
}
ALL_CASES = {**CASES, **EXAMPLES}
INTERRUPTED = "Связь прервалась. Сохранены только полученные ответы. Ожидающие и постоянные коды не прочитаны."


@dataclass(frozen=True)
class Endpoint:
    method: str = "usb"
    port: str = "COM12"
    baud: int = 38400
    case: str = "log"

    def __post_init__(self):
        if (
            self.method not in METHODS
            or self.port not in PORTS
            or self.baud not in RATES
            or self.case not in ALL_CASES
        ):
            raise ValueError("Неизвестный вариант учебного подключения")

    @property
    def device(self):
        if self.method == "usb":
            return f"{self.port} · {number(self.baud)} бит/с"
        return "ELM327 · COM7 · SPP" if self.method == "spp" else "ELM327 LE · GATT"

    def probe(self):
        if self.case == "absent" or (self.method == "usb" and self.port == "COM8"):
            return None
        # Учебный ответ на ATI проходит тот же разбор, что и в USB-проверке.
        channel = ModelChannel(self.method, {"ATI": b"ELM327 v1.5"})
        channel.open()
        try:
            return _identify(channel, None)
        finally:
            channel.close()


class Simulation:
    """Номера сеансов уникальны в окне. Согласие не входит в состояние сеанса."""

    def __init__(self):
        self.ids = count(1)
        self.reset()

    def reset(self):
        self.close()
        self.endpoint = Endpoint()
        self.book = Book(self)
        self.extended = set()
        self.timelines = {}
        self.samples = {}
        self.records = {}
        self.sources = {}
        self.new_car = None
        self.cards = {
            "demo-logan": Card("demo-logan", "Renault Logan II", 84620, suffix="4821"),
            "demo-kalina": Card("demo-kalina", "Lada Kalina", 112430, suffix="1526"),
        }
        self.links = []
        self.past = {}
        for i, (profile, kind, day, km) in enumerate(
            (
                ("logan", "clean", "04T10:40", 83780),
                ("kalina", "ok", "10T12:20", 112100),
                ("logan", "prior", "18T16:20", 84376),
                ("kalina", "ok", "23T12:35", 112430),
            )
        ):
            key = f"past-{i}"
            when = datetime.fromisoformat("2026-12-" + day)
            self.past[key] = replace(
                scenario(profile),
                session=key,
                kind=kind,
                vehicle_id="demo-" + profile,
                started=when.isoformat(),
                stamp=when.strftime("%d дек. %Y · %H:%M"),
                km=km,
                readings=measurements(kind)[:4],
                issues=fixture(kind).issues,
            )
            self.sources[key] = Endpoint()
        self.last_time = datetime(2026, 12, 25, 10, 41)

    def close(self):
        self.live = None
        self.verified = None
        self.version = None
        self.pending = None

    def select(self, endpoint):
        self.close()
        self.endpoint = endpoint

    def verify(self):
        self.close()
        self.version = self.endpoint.probe()
        if self.version:
            self.verified = self.endpoint
        return self.version

    def begin(self):
        if self.verified != self.endpoint or self.pending is not None:
            raise ValueError("Сначала проверьте адаптер")
        self.pending = object()
        return self.pending

    def finish(self, ticket, private):
        if (
            ticket is None
            or ticket is not self.pending
            or self.endpoint != self.verified
        ):
            raise ValueError("Это чтение уже завершено или отменено")
        self.pending = None
        mode = self.endpoint.case
        if mode in ("noecu", "setup"):
            self.close()
            return None
        d = scenario("kalina" if mode in ("ok", "manual") else "logan")
        if mode == "repair":
            d = replace(
                d,
                readings=measurements(mode)[:4],
                issues=fixture(mode).issues,
                changes=(
                    "P0301 не повторился при этой проверке.",
                    "P0133 не повторился при этой проверке.",
                    "Причина прежних ошибок не подтверждена.",
                ),
            )
        elif mode == "partial":
            d = replace(
                d,
                issues=fixture(mode).issues,
                changes=(
                    "Получен только сохранённый код P0301.",
                    "Остальные группы и стоп-кадр не прочитаны.",
                ),
            )
        elif mode in EXAMPLES:
            d = replace(
                d,
                issues=fixture(mode).issues,
                readings=measurements(mode)[:4],
                changes=("Учебная проверка · " + EXAMPLES[mode][1],),
            )
        if private or mode in ("fresh", "missing", "conflict", "manual"):
            d = replace(
                d,
                profile="",
                suffix="",
                binding="private"
                if private
                else "missing"
                if mode == "manual"
                else mode,
                km=None,
                changes=("Нет сопоставимой проверки этой машины.",),
            )
            if mode == "fresh" and self.new_car and not private:
                d = self._linked(d, self.new_car, "vin")
        else:
            d = self._linked(d, "demo-" + d.profile, "vin")
        sid = "demo-" + str(next(self.ids))
        self.last_time = max(
            self.last_time + timedelta(minutes=1),
            datetime(
                2026, 12, 25, 19 if mode == "ok" else 10, 0 if mode == "ok" else 42
            ),
        )
        d = replace(
            d,
            session=sid,
            kind=mode,
            started=self.last_time.isoformat(),
            stamp=self.last_time.strftime("%d дек. %Y · %H:%M"),
        )
        self.records[sid] = d
        self.sources[sid] = self.endpoint
        if d.partial or mode in ("stopped", "gap"):
            self.close()
        else:
            self.live = sid
        return sid

    def record(self, sid):
        return self.records[sid] if sid in self.records else self.past[sid]

    def _store(self, d):
        rows = self.records if d.session in self.records else self.past
        rows[d.session] = d
        return d

    def _linked(self, d, key, method):
        car = self.cards[key]
        return replace(
            d,
            vehicle_id=key,
            profile={"demo-logan": "logan", "demo-kalina": "kalina"}.get(key, "new"),
            binding=method,
            title=car.name,
            km=car.km,
            suffix=car.suffix if method == "vin" else "",
        )

    def save_card(self, key, **fields):
        values = validate_card(**fields)
        if key is None:
            key = f"demo-card-{len(self.cards) + 1}"
        old = self.cards.get(key)
        self.cards[key] = Card(key, *values, suffix=old.suffix if old else "")
        for d in (*self.records.values(), *self.past.values()):
            if d.vehicle_id == key:
                self._store(replace(d, title=values[0]))
        return key

    def bind(self, sid, key=None, *, new=None):
        d = self.record(sid)
        if d.binding == "private":
            raise UsbError("Приватная запись остаётся без привязки.")
        method = "manual"
        if new is not None:
            key = self.save_card(None, **new)
            if d.binding == "fresh":
                method = "vin"
                self.new_car = key
                self.cards[key] = replace(self.cards[key], suffix="6712")
        if d.vehicle_id == key and not (key is None and d.binding == "fresh"):
            return d
        if key is not None and key not in self.cards:
            raise UsbError("Карточка не найдена.")
        result = (
            self._linked(d, key, method)
            if key
            else replace(
                d,
                vehicle_id=None,
                profile="",
                title="",
                binding="none",
                km=None,
                suffix="",
            )
        )
        self.links.append((sid, d.vehicle_id, key))
        return self._store(result)

    def memo(self, sid, text):
        return self._store(
            replace(self.record(sid), memo=clean(text, 800, multiline=True))
        )

    def check(self, sid):
        d = self.record(sid)
        result = fixture(d.kind)
        return Check(
            sid,
            d.vehicle_id,
            d.name,
            d.started,
            d.source,
            self.sources[sid].method,
            d.binding,
            result.status,
            d.km,
            d.memo,
            result.protocol,
            result,
            "demo",
        )

    def catalog(self):
        return self.cards, [
            self.check(sid) for sid in reversed((*self.past, *self.records))
        ]

    def changes(self, sid):
        now = self.check(sid)
        address = now.result.blocks[0].address
        for old in self.catalog()[1]:
            if compatible(old, now, address):
                return differences(old, now, address)
        return ("Нет сопоставимой проверки этой машины.",)
