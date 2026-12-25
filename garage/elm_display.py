"""Вывод сеанса виртуального адаптера и его журнала в терминал."""

from .display import frame_lines, header
from .virtual_elm import Session


def render_session(session: Session, *, trace: bool = False) -> str:
    recording = session.recording
    lines = header(recording, "Виртуальный ELM327")
    for frame in session.frames:
        lines.extend(["", *frame_lines(recording, frame)])
    if session.error is not None:
        error = session.error
        lines.extend(
            ["", f"Опрос остановлен на {error.command} ({error.status}) — {error}."]
        )
    if trace:
        lines.extend(["", "Журнал обмена · границы частей отмечены знаком |"])
        for entry in session.trace:
            sent = entry.request.decode("ascii")
            parts = " | ".join(
                ascii(c.data.decode("ascii", "backslashreplace")) for c in entry.chunks
            )
            lines.append(
                f"→ {sent!r}  ← {parts or 'нет ответа'}  ({entry.elapsed_ms} мс)"
            )
    return "\n".join(lines)
