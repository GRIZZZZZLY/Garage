"""Клиент учебного ELM327. Один запрос завершается только приглашением >."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from .decoder import Reading, decode

INITIALIZATION = ("ATZ", "ATE0", "ATL0", "ATS1", "ATH0", "ATSP0")
# Расширение декодера для новых файлов не даёт разрешения посылать новые запросы.
POLL = ("010C", "0105", "010D", "03", "07", "0A")
TIMEOUT_MS = 500
MAX_REPLY_BYTES = 2048


@dataclass(frozen=True)
class Chunk:
    data: bytes
    delay_ms: int = 0  # Задержка с предыдущей части, для первой — с запроса.


class Link(Protocol):
    def exchange(self, request: bytes) -> Iterable[Chunk]:
        """Один запрос с завершающим CR и последовательность частей ответа."""
        ...


@dataclass(frozen=True)
class Exchange:
    request: bytes
    chunks: tuple[Chunk, ...]
    elapsed_ms: int


class ElmError(Exception):
    """После этой ошибки продолжать опрос в том же сеансе нельзя."""

    def __init__(self, command: str, status: str, reason: str):
        super().__init__(reason)
        self.command = command
        self.status = status


def _payload(command: str, data: bytes) -> str:
    """Отбрасываем только точное эхо в первой строке. Ожидается один блок."""
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        raise ElmError(command, "protocol", "в ответе есть байты вне ASCII") from None
    lines = [s for s in text.replace("\r", "\n").split("\n") if s.strip(" ")]
    if lines and lines[0] == command:
        lines.pop(0)
    if len(lines) != 1:
        raise ElmError(command, "protocol", "ожидалась одна строка ответа без эха")
    return lines[0]


class ElmClient:
    def __init__(self, link: Link, *, steps: int | None = None):
        """Приложение задаёт число полных циклов до первого обращения к каналу.

        Без steps сохраняется режим отдельных вызовов read для проверок клиента.
        В этом режиме действует тот же закрытый перечень команд.
        """
        if steps is not None and (type(steps) is not int or steps < 1):
            raise ValueError("нужно положительное целое число шагов опроса")
        self._link = link
        self._state = "new"
        self._remaining = None if steps is None else steps * len(POLL)
        self._next = 0
        self.trace: list[Exchange] = []

    def initialize(self) -> None:
        if self._state != "new":
            raise ValueError("повторная инициализация в этом сеансе запрещена")
        self._state = "initializing"
        for command in INITIALIZATION:
            reply = self._exchange(command)
            valid = reply.startswith("ELM327 ") if command == "ATZ" else reply == "OK"
            if not valid:
                self._state = "stopped"
                raise ElmError(
                    command, "initialization", "адаптер не подтвердил настройку"
                )
        self._next = 0
        self._state = "ready"

    def read(self, command: str) -> Reading:
        if self._state != "ready":
            raise ValueError("сеанс не готов к опросу")
        reply = self._exchange(command)
        if reply == "?":
            return Reading(command, reply, "unsupported")
        return decode(command, reply)

    def _permitted(self, command: str) -> bool:
        if type(command) is not str:
            return False
        if self._state == "initializing":
            return (
                self._next < len(INITIALIZATION)
                and command == INITIALIZATION[self._next]
            )
        if self._state != "ready":
            return False
        if self._remaining is None:
            return command in POLL
        return self._remaining > 0 and command == POLL[self._next % len(POLL)]

    def _exchange(self, command: str) -> str:
        # Проверяем всю строку и место в плане прямо перед отправкой. Никаких
        # исправлений регистра, пробелов или символов завершения команды.
        if not self._permitted(command):
            if self._remaining is not None:
                self._state = "stopped"
            raise ValueError("команда не разрешена для этого сеанса")
        request = command.encode("ascii") + b"\r"
        # До полного ответа нельзя послать вторую команду. При исключении
        # сеанс остаётся остановленным, даже если канал вернул неожиданную ошибку.
        phase = self._state
        self._state = "stopped"
        received = bytearray()
        chunks = []
        elapsed = 0
        try:
            for chunk in self._link.exchange(request):
                if not chunk.data or chunk.delay_ms < 0:
                    raise ElmError(command, "protocol", "неверная часть ответа")
                if elapsed + chunk.delay_ms > TIMEOUT_MS:
                    break
                elapsed += chunk.delay_ms
                if len(received) + len(chunk.data) > MAX_REPLY_BYTES:
                    raise ElmError(command, "protocol", "ответ слишком длинный")
                chunks.append(chunk)
                received.extend(chunk.data)
                if b">" not in chunk.data:
                    continue
                if received.index(b">") != len(received) - 1:
                    raise ElmError(
                        command, "protocol", "лишние данные после приглашения >"
                    )
                reply = _payload(command, bytes(received[:-1]))
                if reply == "UNABLE TO CONNECT":
                    raise ElmError(
                        command, "unable", "нет соединения (UNABLE TO CONNECT)"
                    )
                self._next += 1
                if phase == "ready" and self._remaining is not None:
                    self._remaining -= 1
                if self._remaining != 0:
                    self._state = phase
                return reply
            elapsed = TIMEOUT_MS
            raise ElmError(
                command, "timeout", f"за {TIMEOUT_MS} мс не получено приглашение >"
            )
        except OSError as exc:
            raise ElmError(command, "disconnected", "канал связи закрыт") from exc
        finally:
            self.trace.append(Exchange(request, tuple(chunks), elapsed))
