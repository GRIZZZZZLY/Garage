"""Отчёт и ответы по единственной выбранной проверке. Нет доступа к устройствам."""

from html import escape
import re
from . import __version__
from .history import compatible, differences
from .obd import CODES
from .pids import PROTOCOLS
from .results import STATES
from .series import NAMES, PIDS


def answer(record, question, previous=None, *, concise=False):
    q = question.strip().casefold()
    result = record.result
    if not result:
        return "В этой записи нет ответов базовой диагностики."
    requested = dict.fromkeys(re.findall(r"\b[PCBU][0-3][0-9A-F]{3}\b", q.upper()))
    issues = [x for x in result.issues if not requested or x.code in requested]
    lines = [
        record.display_date
        + " · "
        + ("Учебные данные" if record.origin == "demo" else "Из журнала USB")
    ]
    if (
        result.status != "ok"
        or not result.blocks
        or any(
            b.get(k).status not in ("ok", "empty") for b in result.blocks for k in CODES
        )
    ):
        lines.append("Чтение неполное. Выводы ограничены полученными ответами.")
    for code in requested:
        if not any(i.code == code for i in issues):
            lines.append(f"{code} в полученных ответах не найден.")
    if requested and not issues:
        if record.codes:
            lines.append("Другие найденные коды — " + ", ".join(record.codes) + ".")
        return "\n".join(lines)
    if requested or any(
        s in q
        for s in (
            "ошиб",
            "код",
            "итог",
            "сервис",
            "провер",
            "показ",
            "данн",
            "кадр",
            "измен",
            "причин",
            "сравн",
        )
    ):
        if result.clean:
            lines.append(
                "Три группы прочитаны без кодов. Другие системы не оценивались."
            )
        for i in issues:
            lines.append(f"{i.code} · {i.title} · {i.group} · {i.address}.")
            if concise:
                continue
            lines.append(
                "Стоп-кадр · "
                + (i.freeze or "для этого кода нет подтверждённых данных.")
            )
            if i.code == "P0301":
                lines.append(
                    "Гипотезы для проверки в сервисе — зажигание, подача топлива или компрессия в первом цилиндре."
                )
            elif i.code == "P0133":
                lines.append(
                    "Попросите проверить динамику сигнала датчика кислорода, его цепь и герметичность выпуска. Причина пока неизвестна."
                )
        for b in result.blocks:
            absent = [
                name
                for k, name in CODES.items()
                if b.get(k).status not in ("ok", "empty")
            ]
            if absent:
                lines.append(
                    b.address + " · не прочитаны группы — " + ", ".join(absent) + "."
                )
            if "показ" in q or "данн" in q:
                lines.append("Показания блока " + b.address)
                lines.extend(
                    n + " · " + b.get(f"01{pid:02X}").text
                    for n, pid in zip(NAMES, PIDS)
                    if f"01{pid:02X}" in b.fields
                )
            if not concise and compatible(previous, record, b.address):
                lines.extend(differences(previous, record, b.address))
        if not concise:
            lines.append(
                "Один код не определяет неисправную деталь. Связь между кодами не установлена."
            )
    else:
        lines.append(
            "Могу объяснить полученные коды, показания и стоп-кадр. Для этого вопроса недостаточно данных."
        )
    text = "\n".join(lines)
    return text.replace("\u00a0", " ") if concise else text


def safe(value):
    # Даже добровольно включённые заметки не должны уносить VIN и длинные идентификаторы.
    value = re.sub(
        r"(?i)(?:[0-9a-f]{2}[\s:-]+){16}[0-9a-f]{2}|[a-z0-9]{17,}", "…", str(value)
    )
    return (
        "<br>".join(escape(value[i : i + 48]) for i in range(0, len(value), 48))
        if " " not in value
        else escape(re.sub(r"\S{45}", lambda m: m[0] + "\u200b", value)).replace(
            "\n", "<br>"
        )
    )


def report(record, shop=False, notes=False, works=(), previous=None, address=None):
    result = record.result
    # В техническом варианте разделяем строки обмена и уплотняем заголовки групп.
    spacing = "p{margin:6px 0}h3{margin:11px 0}" if shop else "p{margin:3px 0}"
    parts = [
        '<!doctype html><html lang="ru"><meta charset="utf-8"><style>@page{size:A4;margin:16mm}body{max-width:780px;margin:20px auto;color:#14202e;background:white;font:14px Arial;line-height:1.45;overflow-wrap:anywhere}h2{color:#354559;break-after:avoid}p{line-height:18px}h1{font-size:23px}'
        + spacing
        + "</style><body>"
    ]

    def put(value, tag="p"):
        parts.append(f"<{tag}>{safe(value)}</{tag}>")

    put(f"Garage {__version__} · " + ("Для сервиса" if shop else "Для владельца"), "h1")
    put(
        ("Учебные данные" if record.origin == "demo" else "Запись USB")
        + " · "
        + record.display_date
    )
    if record.origin == "demo":
        put(
            {
                "demo-kalina": "Учебная карточка · Lada Kalina",
                "demo-logan": "Учебная карточка · Renault Logan II",
            }.get(record.vehicle_id, "Отдельная учебная проверка")
        )
    if record.km is not None:
        put(f"Пробег на момент проверки · {record.km} км")
    put("Результат проверки", "h2")
    put(STATES.get(result.status, "Не завершено"))
    if result.failure:
        put(STATES.get(result.failure, "Нет полного ответа"))
    if result.clean:
        put("В прочитанных группах кодов нет. Исправность всех узлов не подтверждена.")
    if shop:
        put(PROTOCOLS.get(result.protocol, "Протокол неизвестен"))
    elif result.issues:
        put(
            "Коды показывают, что зарегистрировал блок. По ним одним нельзя определить неисправную деталь."
        )
    for b in result.blocks:
        put("Ответ " + b.address, "h2")
        for issue in b.issues:
            put(f"{issue.code} · {issue.title} · {issue.group}")
            put(
                "Условия регистрации · "
                + (issue.freeze or "стоп-кадр этого кода не получен")
            )
        for k, title in CODES.items():
            put(title + " · " + b.get(k).text)
        for n, pid in zip(NAMES, PIDS):
            key = f"01{pid:02X}"
            if key in b.fields:
                put(n + " · " + b.get(key).text)
        if shop:
            put("Обмен с блоком", "h3")
            for key, field in b.fields.items():
                put(
                    key
                    + " · "
                    + field.text
                    + " · "
                    + (" / ".join(field.raw) or "исходная строка отсутствует")
                )
        if address == b.address and compatible(previous, record, address):
            put("Изменения с " + previous.display_date, "h3")
            for line in differences(previous, record, address):
                put(line)
            put("Отсутствие повторного кода не доказывает устранение причины.")
    if notes and record.memo:
        put("Заметка владельца", "h2")
        put(record.memo)
    if works:
        put("Обслуживание", "h2")
        for job in works:
            put(job.summary())
            if notes:
                put(job.note)
    put("Что уточнить в сервисе", "h2")
    put(
        "При каких условиях повторяется симптом? Совпадают ли адрес, коды и показания с проверенным прибором? Проверка не устанавливает причину и не заменяет осмотр."
    )
    return "".join(parts) + "</body></html>"
