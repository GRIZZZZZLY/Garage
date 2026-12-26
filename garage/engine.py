"""Два отдельных действия OBD-II с общей проверкой адаптера и протокола."""

from dataclasses import dataclass, field
from datetime import datetime
from threading import Event

from . import PROFILES, __version__
from . import adapter_check as observation
from .diagnostics import Snapshot
from .engine_log import journal
from .obd import REQUESTS
from .pids import (
    KEY_PIDS,
    OTHER_PIDS,
    PROTOCOLS,
    Page,
    lines,
    parse_pages,
    protocol_code,
)
from .usb import (
    CloseError,
    Port,
    UsbError,
    _check_cancel,
    _connection,
    _identify,
    _response,
    _validate,
)

# Убираем прежние пользовательские заголовки, выключаем запоминание протокола.
# Автопоиск выполняет ELM при первом 0100. Ввод из окна или файла в план не входит.
_SETUP = ("ATD", "ATM0", "ATS1", "ATH1", "ATCAF1", "ATSP0")
_MAPS = ("0100", "0120", "0140", "0160", "0180", "01A0", "01C0", "01E0")
_WIRE = {
    q: q.encode("ascii") + b"\r" for q in (*_SETUP, *_MAPS, *REQUESTS, "ATDPN", "ATPC")
}


def _now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


@dataclass
class Session:
    profile: str | None = None
    identify: bool = field(default=False, init=False)
    match: object = field(default=None, init=False, repr=False)
    session_id: int | None = field(default=None, init=False)
    started: str = field(default_factory=_now)
    version: str = __version__
    protocol: str | None = None
    status: str = "interrupted"
    reason: str = ""
    pages: list[Page] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    basic: bool = False
    snapshot: Snapshot | None = None
    duration: int = field(default=0, init=False)
    requested: tuple = field(default=(), init=False)
    self_tests: bool = field(default=False, init=False)
    test_reply: list = field(default_factory=list, init=False)
    trace: list = field(default_factory=list, init=False)
    marks: list = field(default_factory=list, init=False)
    capture: object = field(default=None, init=False, repr=False)

    progress: object = field(default=None, init=False, repr=False)

    def announce(self, text):
        if self.progress:
            self.progress(text)

    def start(self, command):
        self.events.append({"time": _now(), "request": command, "status": "incomplete"})

    def accept(self, **fields):
        observation.engine_reply(self, **fields)
        self.events[-1].update(status="ok", received=_now(), **fields)

    def details(self):
        from .capabilities import CATALOG
        from .codes import saved_definitions

        return {
            **(
                {
                    "trace": self.trace,
                    "marks": self.marks,
                    "duration": self.duration,
                    "requested": list(self.requested),
                }
                if self.duration
                else {}
            ),
            **({"self_tests": self.test_reply} if self.self_tests else {}),
            "kind": "monitor"
            if self.duration
            else "basic"
            if self.basic
            else "supported",
            "catalog": CATALOG,
            **(
                {"explanations": saved_definitions(self.snapshot)} if self.basic else {}
            ),
            "identity": self.match.message
            if self.match
            else "VIN не запрашивался."
            if not self.identify
            else "Распознавание не завершено.",
            "fields": list(self.match.fields) if self.match else [],
            "events": self.events,
            "reason": self.reason,
        }

    def next_command(self) -> str | None:
        """Разрешаем только следующий шаг после принятого ответа."""
        if not self.events or self.events[-1]["status"] != "ok":
            return None
        prefix = ("ATI", *_SETUP, "0100", "ATDPN")
        n = len(self.events)
        if n < len(prefix):
            return prefix[n]
        if not self.protocol or not self.pages or self.events[-1]["request"] == "ATPC":
            return None
        if self.basic:
            if self.snapshot is None:
                return None
            return self.snapshot.next_request() or "ATPC"
        base = self.pages[-1].base
        if any(p.more and p.address for p in self.pages if p.base == base):
            index = base // 32 + 1
            return _MAPS[index] if index < len(_MAPS) else None
        return "ATPC"

    def summary(self):
        if self.duration:
            from .series import NAMES, PIDS, measured, rate

            summary = [
                "Мониторинг USB · " + self.started,
                self.reason or "Запись завершена. Порт закрыт.",
            ]
            for p in self.pages:
                for i, pid in enumerate(PIDS):
                    if pid in p.pids and pid in self.requested:
                        points = measured(self.trace, self.protocol, p.address, pid)
                        freq = rate(points)
                        summary.append(
                            f"{p.address} · {NAMES[i]} · получено {sum(v is not None for t, v in points)} из {len(points)}"
                            + (f" · {freq:.2f} Гц" if freq else "")
                        )
            return "\n".join(summary)
        if self.basic:
            label = (
                "Проверка автомобиля"
                if self.match and self.match.token
                else PROFILES.get(self.profile, "Без привязки")
            )
            title = f"{label} · USB ELM327 · {self.started}\nБазовое чтение"
            state = {
                "ok": "Чтение завершено. Порт закрыт.",
                "partial": "Не все ответы получены. Порт закрыт.",
            }.get(self.status, "Чтение не завершено. " + self.reason)
            body = (
                self.snapshot.render()
                if self.snapshot
                else "Показания, коды и стоп-кадр не проверены."
            )
            if self.match:
                title += "\n" + self.match.message
            return f"{title}\n{state}\n{body}"
        result = [
            f"{PROFILES.get(self.profile, 'Без привязки')} · USB ELM327 · {self.started}",
            "Протокол — " + PROTOCOLS.get(self.protocol, "не установлен")
            if self.pages and all(p.address for p in self.pages)
            else "Линия обмена не подтверждена. Нет проверенного адреса блока.",
        ]
        if self.status == "ok":
            result.append("Чтение завершено. Порт закрыт.")
        elif self.status == "partial":
            result.append("Получен только первый диапазон. Порт закрыт.")
        else:
            result.append("Чтение не завершено. " + self.reason)
            if self.pages:
                result.append("Ниже только полученная часть результата.")
        for address in dict.fromkeys(p.address for p in self.pages):
            pages = [p for p in self.pages if p.address == address]
            result.extend(
                ["", f"Ответ {address}" if address else "Адрес блока недоступен"]
            )
            for pid, title in KEY_PIDS.items():
                flag = "заявлено" if pid in pages[0].pids else "не заявлено"
                result.append(f"{pid:02X}  {title} — {flag}")
            for page in pages:
                numbers = (
                    " ".join(f"{n:02X}" for n in page.pids) or "нет отмеченных PID"
                )
                result.append(f"01{page.base:02X} · {numbers}")
            if pages[-1].more:
                result.append("Следующий диапазон не проверен.")
            for page in pages:
                for pid in page.pids:
                    if pid in OTHER_PIDS:
                        result.append(f"{pid:02X}  {OTHER_PIDS[pid]}")
        result.extend(
            [
                "",
                "Текущие значения не запрашивались. Состояние двигателя неизвестно.",
            ]
        )
        return "\n".join(result)


def _ask(device, session, command, cancel):
    # Передача только заранее заданных байтов. Пустая строка на ELM повторила бы запрос.
    if (
        type(command) is not str
        or command not in _WIRE
        or command != session.next_command()
    ):
        raise UsbError("Запрос вне разрешённого списка.")
    _check_cancel(cancel)
    wire = _WIRE[command]
    session.start(command)
    observation.begin(command)
    if device.write(wire) != len(wire):
        raise UsbError("Запрос передан не полностью. Повтор отключён.")
    timeout = 15 if command == "0100" else 3
    return lines(
        command,
        _response(device, cancel, timeout, 2048),
        allow_no_data=command in REQUESTS,
    )


def _ok(device, session, command, cancel):
    if _ask(device, session, command, cancel) != ["OK"]:
        raise UsbError(f"Адаптер не подтвердил {command}.")
    session.accept(reply="OK")


def _read(device, session, cancel):
    session.announce("Проверяем ответ адаптера…")
    session.start("ATI")
    session.accept(reply=_identify(device, cancel))
    for command in _SETUP:
        _ok(device, session, command, cancel)

    session.announce(
        "Устанавливаем связь с автомобилем · определяем протокол и адреса OBD-II…"
    )
    expected = set()
    for i, command in enumerate(_MAPS):
        reply = _ask(device, session, command, cancel)
        try:
            pages = parse_pages(i * 32, reply)
        except UsbError as exc:
            raise UsbError(str(exc), status="broken") from None
        if i and {page.address for page in pages} != expected:
            raise UsbError("Состав ответивших блоков изменился. Данные не объединены.")
        if i and any(session.protocol not in p.protocols for p in pages):
            raise UsbError("Заголовок не соответствует установленному протоколу.")
        session.pages.extend(pages)
        session.accept(
            blocks=[
                {
                    "address": p.address,
                    "raw": p.raw,
                    "mask": f"{p.mask:08X}",
                    "pids": [f"{n:02X}" for n in p.pids],
                    "more": p.more,
                }
                for p in pages
            ]
        )
        if i == 0:
            answer = _ask(device, session, "ATDPN", cancel)
            code = protocol_code(answer)
            if any(code not in p.protocols for p in pages):
                raise UsbError("Протокол не соответствует заголовку ответа.")
            session.protocol = code
            session.accept(reply=answer[0])
            session.announce(
                (
                    PROTOCOLS[code]
                    if all(p.address for p in pages)
                    else "Линия не подтверждена"
                )
                + " · Определяем доступные данные…"
            )
            if session.basic:
                session.snapshot = Snapshot(code, pages)
                if session.identify:
                    from .identity import identify

                    session.announce(
                        PROTOCOLS[code] + " · Локальное распознавание автомобиля…"
                    )
                    session.match = identify(device, code, cancel)
                while command := session.snapshot.next_request():
                    phase = (
                        "показания"
                        if command.startswith("01")
                        else "стоп-кадр"
                        if command.startswith("02")
                        else "диагностические коды"
                    )
                    session.announce(PROTOCOLS[code] + " · Читаем " + phase + "…")
                    reply = _ask(device, session, command, cancel)
                    blocks = session.snapshot.record(command, reply)
                    session.accept(blocks=blocks, reply=reply)
                break
        expected = {p.address for p in pages if p.more}
        if not expected or None in expected:
            break
    if session.self_tests:
        from .series import plan, sample

        addresses = plan(session.pages, (1,)).get(1)
        if addresses:
            session.announce("Проверяем состояние самотестов и лампы…")
            session.test_reply = sample(device, session.protocol, cancel, 1, addresses)[
                "raw"
            ]
    if session.duration:
        from .series import acquire

        acquire(device, session, cancel)
    session.announce("Завершаем обмен и закрываем порт…")
    _ok(device, session, "ATPC", cancel)


def read_supported(
    selection: Port | str,
    baud: int,
    profile: str | None = None,
    *,
    confirmed: bool = False,
    vehicle_confirmed: bool = False,
    cancel: Event | None = None,
    return_session=False,
    progress=None,
) -> str | Session:
    """Согласие на проверку адаптера само по себе не разрешает чтение с машины."""
    return _run(
        selection,
        baud,
        profile,
        confirmed,
        vehicle_confirmed,
        cancel,
        basic=False,
        return_session=return_session,
        progress=progress,
    )


def read_basic(
    selection: Port | str,
    baud: int,
    profile: str | None = None,
    *,
    confirmed: bool = False,
    vehicle_confirmed: bool = False,
    basic_confirmed: bool = False,
    cancel: Event | None = None,
    return_session=False,
    progress=None,
    keep_partial=False,
) -> str | Session:
    """Разрешение на карты поддержки не распространяется на чтение данных."""
    if basic_confirmed is not True:
        raise UsbError("Подтвердите чтение показаний, кодов и стоп-кадра.")
    return _run(
        selection,
        baud,
        profile,
        confirmed,
        vehicle_confirmed,
        cancel,
        basic=True,
        return_session=return_session,
        progress=progress,
        keep_partial=keep_partial,
    )


def read_monitor(
    selection,
    baud,
    *,
    confirmed=False,
    vehicle_confirmed=False,
    monitor_confirmed=False,
    duration=60,
    parameters=None,
    progress=None,
    keep_partial=False,
    cancel=None,
    capture=None,
):
    if (
        monitor_confirmed is not True
        or type(duration) is not int
        or not 1 <= duration <= 600
    ):
        raise UsbError("Подтвердите отдельную запись от 1 до 600 секунд.")
    from .series import selected

    return _run(
        selection,
        baud,
        None,
        confirmed,
        vehicle_confirmed,
        cancel,
        basic=False,
        requested=selected(parameters),
        progress=progress,
        keep_partial=keep_partial,
        duration=duration,
        return_session=True,
        capture=capture,
    )


def read_vehicle(
    selection,
    baud,
    *,
    confirmed=False,
    vehicle_confirmed=False,
    basic_confirmed=False,
    remember=False,
    self_tests=False,
    progress=None,
    cancel=None,
    keep_partial=False,
):
    """Отдельное согласие на пробу режима 09. Результат не сохраняет исходный VIN."""
    if basic_confirmed is not True:
        raise UsbError("Подтвердите чтение двигателя.")
    return _run(
        selection,
        baud,
        None,
        confirmed,
        vehicle_confirmed,
        cancel,
        basic=True,
        identify=remember is True,
        self_tests=self_tests is True,
        keep_partial=keep_partial,
        progress=progress,
        return_session=True,
    )


def _run(
    selection,
    baud,
    profile,
    confirmed,
    vehicle_confirmed,
    cancel,
    *,
    basic,
    identify=False,
    progress=None,
    return_session=False,
    duration=0,
    requested=(),
    self_tests=False,
    capture=None,
    keep_partial=False,
):
    if profile is not None and (type(profile) is not str or profile not in PROFILES):
        raise UsbError("Сначала выберите автомобиль.")
    if vehicle_confirmed is not True:
        raise UsbError("Требуется отдельное подтверждение опроса автомобиля.")
    _validate(selection, baud, confirmed)
    _check_cancel(cancel)
    session = Session(profile, basic=basic)
    session.progress = progress
    session.duration = duration
    session.requested = requested
    session.self_tests = basic and self_tests
    session.capture = capture
    session.identify = identify
    with journal(session):
        observation.link(session)
        try:
            with _connection(selection, baud, confirmed, cancel) as device:
                _read(device, session, cancel)
            session.announce("Подготавливаем результат…")
            partial = (
                any(None in x["values"].values() for x in session.trace)
                if duration
                else session.snapshot.incomplete
                if session.basic
                else session.pages[-1].more
            )
            session.status = "partial" if partial else "ok"
        except (UsbError, KeyboardInterrupt) as exc:
            observation.failed(exc)
            session.status = (
                "cancelled"
                if isinstance(exc, KeyboardInterrupt) or (cancel and cancel.is_set())
                else "error"
            )
            session.reason = str(exc) or "Чтение прервано."
            if session.events and session.events[-1]["status"] == "incomplete":
                session.events[-1].update(
                    status=getattr(exc, "status", session.status),
                    reason=session.reason,
                    ended=_now(),
                )
            if isinstance(exc, (CloseError, KeyboardInterrupt)):
                raise
            if duration and keep_partial and session.trace:
                return session
            if (
                session.status in ("error", "cancelled")
                and return_session
                and keep_partial
                and session.snapshot
                and session.snapshot.results
            ):
                # Только мастер. Журнал завершит запись до выхода из контекста.
                return session
            reason = session.summary()
            if (
                session.protocol is None
                and session.events
                and session.events[-1]["request"] == "0100"
                and exc.status in ("nodata", "unable")
            ):
                reason = "Ответил адаптер. Автомобиль не ответил.\n" + reason
            error = UsbError(reason, status=getattr(exc, "status", "error"))
            error.attempt = session
            raise error from None
    if session.match and session.match.vehicle:
        from .identity import attach

        attach(session.session_id, session.match)
    return session if return_session else session.summary()
