"""Отчёт и ответы по единственной выбранной проверке. Нет доступа к устройствам."""

from html import escape
import re
from . import __version__
from .history import compatible, differences
from . import review
from .obd import CODES
from .pids import PROTOCOLS
from .results import STATES
from .codes import catalog
from .series import NAMES, PIDS


def source(record):
    if record.origin == "file":
        return record.name
    return (
        "Учебные данные"
        if record.origin == "demo"
        else f"Запись USB · № {record.session_id}"
    )


def answer(record, question, previous=None, *, concise=False):
    q = question.strip().casefold()
    if record.result and q in [s.casefold() for s in review.QUESTIONS]:
        return review.analyse(record, before=previous).text(
            question=next(s for s in review.QUESTIONS if s.casefold() == q)
        )
    result = record.result
    if not result:
        return "В этой записи нет ответов базовой диагностики."
    requested = dict.fromkeys(re.findall(r"\b[PCBU][0-3][0-9A-F]{3}\b", q.upper()))
    issues = [x for x in result.issues if not requested or x.code in requested]
    lines = [record.display_date + " · " + source(record)]
    if (
        result.status != "ok"
        or not result.blocks
        or any(
            b.get(k).status not in ("ok", "empty") for b in result.blocks for k in CODES
        )
    ):
        lines.append("Чтение неполное. Выводы ограничены полученными ответами.")
    book = catalog()
    if book.warning and (requested or issues):
        lines.append(book.warning)
    for code in requested:
        if not any(i.code == code for i in issues):
            lines.append(result.absent(code))
            definition = book.resolve(code)
            lines.append("Справка · " + code + " · " + definition.summary)
            if not concise:
                lines.append(definition.checks)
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
        if issues and not concise:
            lines.append("Обнаружено в этой проверке")
        for i in issues:
            lines.append(f"{i.code} · {i.title} · {i.group} · {i.address}.")
            if i.reference and not concise:
                lines.append("Текущая справка · " + i.reference)
            if concise:
                continue
            lines.append(
                "Стоп-кадр · "
                + (i.freeze or "для этого кода нет подтверждённых данных.")
            )
            if record.origin == "journal":
                lines.append(i.provenance)
            entry = i.definition
            lines.append(entry.advice or entry.checks)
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
                lines.append(
                    "Для оценки изменений укажите прогрев и режим обеих записей в разборе проверки."
                )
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
    value = review.private(value)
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


def owner_summary(result, analysis):
    """Факты прежде технических обозначений. Не скрываем пробелы в ответах."""
    heading = analysis.heading
    if not result or not result.issues:
        return heading, []
    if not analysis.gaps and not analysis.reason:
        heading = "Коды, полученные при проверке"
    rows = [
        f"{i.code} · {i.title} · {i.group} · блок {i.address}" for i in result.issues
    ]
    return heading, rows


def report(
    record,
    shop=False,
    notes=False,
    works=(),
    previous=None,
    address=None,
    *,
    analysis=None,
    expenses=False,
    event=None,
    costs=(),
):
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
    put(source(record) + " · " + record.display_date)
    if analysis is None and result and result.blocks:
        analysis = review.analyse(record)
    issues = []
    if analysis:
        heading, issues = (
            (analysis.heading, []) if shop else owner_summary(result, analysis)
        )
        put(heading, "h2")
        for line in issues:
            put(line)
        if issues:
            put(
                "По кодам нельзя определить неисправную деталь. Причину нужно проверить."
            )
        if not shop and analysis.step:
            put("Что дальше", "h3")
            put(analysis.step)
            put("Условия и ограничения", "h3")
        # Названия и стоп-кадры приведены в карточках по адресам.
        for line in analysis.text(shop).splitlines()[1:]:
            if line.startswith("Справочник · ") or " · Стоп-кадр " in line:
                continue
            if not shop and (
                line == analysis.step or line.startswith("Получены коды · ")
            ):
                continue
            put(line)
        if event:
            put("Выбранное событие · " + event.day + " · " + event.name)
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
    if record.origin == "journal":
        put(
            "Справочник возможностей при чтении · "
            + (record.catalog or "версия неизвестна")
            + " · ABS и подушки безопасности не проверялись."
        )
    if record.origin == "journal" and (
        record.automatic or record.owner or record.versions or record.warning
    ):
        from . import passport

        put("Паспорт при первой привязке проверки", "h2")
        if record.warning:
            put(record.warning)
        for f in record.automatic:
            if f["value"]:
                put(f"{f['name']} · {f['value']} · {passport.AUTO} · {f['evidence']}")
        for key, value in record.owner:
            put(f"{passport.LABELS[key]} · {value} · {passport.USER}")
        for addr, version in record.versions:
            put(f"ПО {addr} · {version} · {passport.READ}")
    if result.failure:
        put(STATES.get(result.failure, "Нет полного ответа"))
    if result.clean:
        put("В прочитанных группах кодов нет. Исправность всех узлов не подтверждена.")
    if shop:
        put(PROTOCOLS.get(result.protocol, "Протокол неизвестен"))
    elif result.issues and not analysis:
        put("По кодам нельзя определить неисправную деталь. Причину нужно проверить.")
    if result.issues and catalog().warning:
        put(catalog().warning)
    for b in result.blocks:
        put("Ответ " + b.address, "h2")
        if "0101" in b.fields:
            field = b.get("0101")
            if field.status == "ok":
                put(field.value.ignition + " · " + field.value.summary)
                for name, state in field.value.tests:
                    put(name + " · " + state)
                put("Завершение самотеста не подтверждает исправность узла.")
                if shop:
                    put("0101 · " + " ".join(field.raw))
            else:
                put("Лампа и самотесты · " + field.text)
        for issue in b.issues:
            put(
                f"{issue.code} · {issue.group}"
                if issues
                else f"{issue.code} · {issue.title} · {issue.group}"
            )
            if issue.reference:
                put("Текущая справка · " + issue.reference)
            if record.origin == "journal":
                put(issue.provenance)
            if not issue.reference:
                put(issue.definition.checks)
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
        if (
            not analysis
            and address == b.address
            and compatible(previous, record, address)
        ):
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
            put(
                job.summary()
                if expenses
                else f"{job.day} · {job.name} · {job.km} км · {job.category}"
            )
            if notes:
                put(job.note)
    for job in costs:
        put("Расходы · " + job.cost)
    put("Что уточнить в сервисе", "h2")
    put(
        "При каких условиях повторяется симптом? Совпадают ли адрес, коды и показания с проверенным прибором? Проверка не устанавливает причину и не заменяет осмотр."
    )
    return "".join(parts) + "</body></html>"
