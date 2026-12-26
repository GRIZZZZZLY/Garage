"""Переносимая запись базового чтения. Файл разбирается без драйвера и без записи в базу."""

import json
import re
from datetime import datetime
from html import escape
from pathlib import Path
from tempfile import mkdtemp

from . import PROFILES
from .diagnostics import Snapshot
from .engine_log import session_row
from .json_file import check_local, read_json
from .obd import REQUESTS
from .pids import parse_pages
from .usb import UsbError

FORMAT = "garage.obd.v1"
UNLABELLED = "garage.obd.v2"
_FIELDS = {
    "format",
    "profile",
    "source",
    "protocol",
    "support",
    "responses",
    "status",
    "version",
}
_STATES = {
    "ok": "Чтение завершено",
    "partial": "Не все данные получены",
    "error": "Сеанс прерван из-за ошибки",
    "cancelled": "Сеанс отменён",
}
_FAILURES = {
    "timeout": "Истекло время ожидания ответа",
    "broken": "Повреждён или не соответствует запросу ответ блока",
    "unable": "Не удалось установить связь",
    "unsupported": "Адаптер не распознал команду",
    "error": "Ошибка обмена",
    "closing": "Не подтверждено завершение обмена",
}


def _check(condition):
    if not condition:
        raise UsbError("Повреждена запись базового чтения или нарушен порядок ответов.")


def _lines(data):
    _check(isinstance(data, list) and 1 <= len(data) <= 256)
    _check(all(isinstance(s, str) and 0 < len(s) <= 64 for s in data))
    _check(sum(map(len, data)) <= 2048)
    return data


def decode(doc):
    """Пересчитываем всё из ответов. Готовых значений и команд для устройства в файле нет."""
    _check(isinstance(doc, dict))
    if str(doc.get("format", "")).startswith("garage.prototype."):
        raise UsbError("Учебный формат прототипа не поддерживается для записей OBD-II.")
    fields = _FIELDS | {"failure"} if doc.get("status") == "error" else _FIELDS
    _check(set(doc) == fields)
    for key in ("protocol", "version", "source", "status"):
        _check(isinstance(doc[key], str))
    if doc["format"] == FORMAT:
        _check(isinstance(doc["profile"], str) and doc["profile"] in PROFILES)
    else:
        _check(
            doc["format"] == UNLABELLED
            and doc["profile"] is None
            and doc["source"] == "usb"
        )
    _check(doc["protocol"] in tuple("3456789"))
    _check(re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?", doc["version"]))
    _check(doc["source"] in ("usb", "fixture") and doc["status"] in _STATES)
    if doc["status"] == "error":
        _check(isinstance(doc["failure"], str) and doc["failure"] in _FAILURES)
    pages = parse_pages(0, _lines(doc["support"]))
    shot = Snapshot(doc["protocol"], pages)
    responses = doc["responses"]
    _check(isinstance(responses, list) and len(responses) <= len(REQUESTS))
    for answer in responses:
        _check(isinstance(answer, dict) and set(answer) == {"request", "reply"})
        shot.record(answer["request"], _lines(answer["reply"]))
    if doc["status"] in ("ok", "partial"):
        _check(
            shot.next_request() is None
            and shot.incomplete == (doc["status"] == "partial")
        )
    return shot


def render(doc):
    shot = decode(doc)
    state = _STATES[doc["status"]]
    if doc["status"] == "error":
        cause = doc["failure"]
        step = shot.next_request()
        state += "\n" + _FAILURES[cause] + (f" · {step}" if step else "")
    source = (
        "USB ELM327" if doc["source"] == "usb" else "УЧЕБНЫЕ ДАННЫЕ · модель USB ELM327"
    )
    return "\n".join(
        [
            PROFILES.get(doc["profile"], "Без указания машины") + " · " + source,
            "Garage Lab " + doc["version"] + " · " + state,
            shot.render(),
        ]
    )


def read_record(path: Path, *, profile=None, example=False):
    try:
        doc = read_json(path, max_bytes=131072)
        text = render(doc)
        if example and doc["source"] != "fixture":
            raise UsbError("Вместо учебного примера выбран файл другого источника.")
        if (
            doc["profile"] is not None
            and profile is not None
            and doc["profile"] != profile
        ):
            raise UsbError(
                f"Эта запись относится к {PROFILES[doc['profile']]}. Выберите эту машину."
            )
        return doc, "Из файла · без подключения к автомобилю\n" + text.replace(
            "\nGarage Lab ", "\nВерсия записи · Garage Lab ", 1
        )
    except (ValueError, OSError):
        raise UsbError("Не удалось прочитать локальный файл записи OBD-II.") from None


def replay(path: Path, *, profile=None, example=False):
    return read_record(path, profile=profile, example=example)[1]


def session_data(row):
    try:
        return _document(row)
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        StopIteration,
        RecursionError,
    ):
        raise UsbError("Повреждена запись в журнале USB.") from None


def _document(row):
    # Переносим только разобранные ответы OBD. Не копируем события адаптера,
    # текст ошибок, время, сведения об устройстве или готовую сводку из базы.
    info = json.loads(row["details"])
    if info.get("kind") != "basic" or not row["protocol"]:
        raise UsbError(
            "Для отчёта нужен сеанс базового чтения с установленным протоколом."
        )
    events = [e for e in info["events"] if e["status"] == "ok"]
    first = next(e for e in events if e["request"] == "0100")
    # Исправленная привязка и подпись старого профиля остаются локальными.
    profile = (
        row["profile"]
        if "binding" not in row.keys() or row["binding"] == "legacy"
        else None
    )
    doc = {
        "format": FORMAT if profile is not None else UNLABELLED,
        "version": row["version"],
        "profile": profile,
        "source": "usb",
        "protocol": row["protocol"],
        "status": row["status"],
        "support": [b["raw"] for b in first["blocks"]],
        "responses": [
            {"request": e["request"], "reply": e["reply"]}
            for e in events
            if e["request"] in REQUESTS
        ],
    }
    if row["status"] == "error":
        failure = info["events"][-1]
        doc["failure"] = (
            "closing"
            if failure["request"] == "ATPC"
            else failure["status"]
            if failure["status"] in _FAILURES
            else "error"
        )
    return doc


def _html(text, started):
    from .branding import banner

    return f"""<!doctype html>
<html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Garage Lab · Базовое чтение OBD-II</title>
<style>
body{{font:16px/1.5 system-ui,sans-serif;color:#142d37;max-width:48rem;margin:auto;padding:1.2rem}}
h1{{font-size:1.45rem;border-bottom:3px solid #197469;padding-bottom:.5rem}}
section{{white-space:pre-wrap;overflow-wrap:anywhere;break-inside:avoid;margin:1.2rem 0}}
section::first-line{{font-weight:bold;color:#126557}}
@media print{{body{{padding:0;font-size:11pt}}}}
</style>
{banner("Базовое чтение OBD-II")}
Время начала по часам компьютера · {started:%d.%m.%Y %H:%M:%S}
{"".join("<section>" + escape(part) + "</section>" for part in text.split(chr(10) * 2))}
<p>Ограничения · Только опрошенные параметры OBD-II и кадр № 0. Другие блоки и системы
не проверялись. Результаты относятся только к этому сеансу.</p></html>"""


def export_last(profile, target: Path):
    return export_session(profile, target)


def export_session(profile, target: Path, number=None):
    from .inspection import review_text, mark_exported

    row = session_row(profile, number)
    if row is None:
        raise UsbError("В журнале USB нет сеансов этой машины.")
    try:
        doc = session_data(row)
        text = render(doc)
        review, token = review_text(row)
        report = _html(text + "\n\n" + review, datetime.fromisoformat(row["started"]))
        record = json.dumps(doc, ensure_ascii=False, indent=2)
        _check(len(record.encode("utf-8")) <= 131072)
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        StopIteration,
        RecursionError,
    ):
        raise UsbError("Повреждена запись в журнале USB.") from None

    try:
        check_local(target)
        folder = Path(
            mkdtemp(prefix=f"Garage-{doc['profile'] or 'session'}-", dir=target)
        )
        for name, body in (("record.json", record), ("report.html", report)):
            with (folder / name).open("x", encoding="utf-8", newline="\n") as file:
                file.write(body)
        saved = read_json(folder / "record.json", max_bytes=131072)
        _check(saved == doc and render(saved) == text)
        _check((folder / "report.html").read_text(encoding="utf-8") == report)
    except (OSError, ValueError):
        raise UsbError(
            "Не удалось сохранить оба файла. Проверьте локальную папку и место на диске."
        ) from None
    if token is not None:
        mark_exported(row, token)
    return f"В папке {folder.name} сохранены report.html и record.json. Повторный разбор совпал."
