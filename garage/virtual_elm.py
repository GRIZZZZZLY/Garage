"""Виртуальный ELM327 и последовательный опрос учебных отметок в памяти."""

from collections.abc import Iterator
from dataclasses import dataclass

from . import PROFILES
from .elm import (
    INITIALIZATION,
    MAX_REPLY_BYTES,
    POLL,
    Chunk,
    ElmClient,
    ElmError,
    Exchange,
)
from .source import TIMES, Frame, Recording

FAULTS = ("unable", "no-prompt")


class VirtualELM327:
    """Модель одного блока. Задержка измеряется в виртуальном времени."""

    def __init__(
        self,
        *,
        chunk_size: int = 8,
        delay_ms: int = 0,
        fault: str | None = None,
    ):
        if not 1 <= chunk_size <= MAX_REPLY_BYTES:
            raise ValueError(
                f"размер части ответа должен быть от 1 до {MAX_REPLY_BYTES} байт"
            )
        if delay_ms < 0:
            raise ValueError("задержка должна быть неотрицательной")
        if fault is not None and fault not in FAULTS:
            raise ValueError("неизвестный сценарий сбоя")
        self.chunk_size = chunk_size
        self.delay_ms = delay_ms
        self.fault = fault
        self.frame: Frame | None = None
        self._echo = True
        self._linefeed = True

    def _diagnostic_reply(self, command: str) -> str | None:
        if self.fault == "unable" or self.frame is None:
            return "UNABLE TO CONNECT"
        row = next(item for item in self.frame.readings if item.q == command)
        if row.status == "unsupported":
            return "?"
        # Ответы с ошибкой формата тоже попадают в экспорт. Данные из файла
        # не должны подменить границу ответа, эхо или сообщение адаптера.
        if row.raw is not None and row.raw != "NO DATA":
            if not row.raw or any(c not in "0123456789ABCDEF " for c in row.raw):
                raise ElmError(
                    command, "protocol", "недопустимые символы в ответе симулятора"
                )
        return row.raw

    def exchange(self, request: bytes) -> Iterator[Chunk]:
        if not request.endswith(b"\r"):
            raise ValueError("команда должна завершаться символом CR")
        command = request[:-1].decode("ascii")
        if command not in INITIALIZATION and command not in POLL:
            raise ValueError("команда не поддерживается моделью")

        if command == "ATZ":
            self._echo = True
            self._linefeed = True
        echo = self._echo
        if command == "ATE0":
            self._echo = False
        if command == "ATL0":
            self._linefeed = False
        separator = "\r\n" if self._linefeed else "\r"
        diagnostic = command in POLL
        if diagnostic:
            reply = self._diagnostic_reply(command)
        else:
            reply = "ELM327 Garage" if command == "ATZ" else "OK"
        if reply is None:
            return  # Потеря связи. Не будет даже приглашения.
        text = (command + separator if echo else "") + reply + separator
        if not diagnostic or self.fault != "no-prompt":
            text += ">"
        data = text.encode("ascii")
        for offset in range(0, len(data), self.chunk_size):
            delay = self.delay_ms if diagnostic and offset == 0 else 0
            yield Chunk(data[offset : offset + self.chunk_size], delay)


@dataclass(frozen=True)
class Session:
    recording: Recording
    frames: tuple[Frame, ...]
    trace: tuple[Exchange, ...]
    error: ElmError | None


def simulate(
    recording: Recording,
    seconds: int | None = None,
    *,
    steps: int = 1,
    chunk_size: int = 8,
    delay_ms: int = 0,
    fault: str | None = None,
) -> Session:
    """Один сеанс, одна инициализация. При потере связи нет повторов."""
    if (
        not recording.is_training
        or recording.profile not in PROFILES
        or recording.ecu != "test-engine"
    ):
        raise ValueError("для виртуального ELM327 нужна запись учебного блока")
    first = recording.at(seconds)
    start = TIMES.index(first.seconds)
    if type(steps) is not int or not 1 <= steps <= len(TIMES) - start:
        raise ValueError(
            f"для отметки {first.seconds} с допустимо от 1 до {len(TIMES) - start} шагов"
        )
    selected = recording.frames[start : start + steps]
    if len(selected) != steps or any(
        tuple(r.q for r in frame.readings) != POLL for frame in selected
    ):
        raise ValueError("запись не соответствует плану опроса учебного блока")
    adapter = VirtualELM327(chunk_size=chunk_size, delay_ms=delay_ms, fault=fault)
    client = ElmClient(adapter, steps=steps)
    frames = []
    try:
        client.initialize()
    except ElmError as exc:
        return Session(recording, (), tuple(client.trace), exc)

    for original in selected:
        adapter.frame = original
        rows = []
        try:
            for command in POLL:
                rows.append(client.read(command))
        except ElmError as exc:
            # Остальные запросы не выполнялись. У них нет даже статуса ответа.
            frames.append(Frame(original.seconds, tuple(rows)))
            return Session(recording, tuple(frames), tuple(client.trace), exc)
        frames.append(Frame(original.seconds, tuple(rows)))
    return Session(recording, tuple(frames), tuple(client.trace), None)
