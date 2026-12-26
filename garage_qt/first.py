"""Вход и возможности одного сеанса. Разбор ответов остаётся в ядре."""

from PySide6 import QtWidgets as W

from garage.conclusion import make
from garage.capabilities import capabilities, metadata
from garage.pids import PROTOCOLS

from .design import column, row
from .dialogs import notice, paragraph, select, separator
from .history_view import background
from .monitor import import_series, trace
from .section import buttons, page, panel
from .study import stamp
from .widgets import Button, widget

TITLES = {"diag": "Диагностика", "monitor": "Мониторинг", "tune": "Возможности"}
KINDS = {
    "basic": "Базовая проверка",
    "monitor": "Ряд измерений",
    "supported": "Список параметров",
}


def owner_page(win):
    from garage.history import check_from_row

    key, ctx = win.page, win.selection
    caption = "Без подключения к автомобилю"
    if ctx.record is not None:
        caption = f"USB · № {ctx.sid} · {stamp(ctx.record)} · " + KINDS.get(
            ctx.kind, "Запись"
        )
    elif ctx.study:
        caption = ctx.study.caption
    start = Button("primary", "Начать диагностику", "plug", win.open_usb, mode="prime")
    root = page(win, TITLES[key], caption, start)
    root.modern = True
    root.session_id = ctx.sid
    if key == "diag":
        if ctx.record is not None:
            message = (
                make(check_from_row(ctx.record)).explanation
                if ctx.kind == "monitor"
                else "В выбранной записи нет базового снимка. Группы ошибок не проверены."
            )
        elif ctx.attempted:
            message = (
                "Новая проверка не завершена. Предыдущие записи доступны в истории."
            )
        elif win.last:
            message = "Последняя проверка · " + win.last.stamp
        else:
            message = win.log_error or (
                "Открываем журнал…" if win.loading else "Проверок пока нет"
            )
        body = panel(win, root, "Проверка автомобиля", True)
        body.addWidget(paragraph(message, 15, "text"))
        body.addWidget(
            paragraph(
                "Марку выбирать не нужно. Сначала проверьте адаптер USB ELM327. Чтение автомобиля и распознавание по VIN требуют отдельного согласия.",
                14,
            )
        )
        from .codebook import lookup_button
        from .review import toolbar

        if win.expert or ctx.kind == "monitor":
            body.addLayout(toolbar(win, ctx.sid if ctx.kind == "monitor" else None))
        from .adapter_card import shortcut

        body.addWidget(shortcut(win))
        body.addWidget(lookup_button(win))
        if not win.expert:
            from .owner import purpose

            body.insertLayout(0, purpose(win))
        if win.last:
            body.addWidget(
                Button(
                    "last",
                    "Открыть последнюю проверку",
                    "clock",
                    lambda: win.open_record(win.last),
                )
            )
        body.addLayout(
            buttons(
                win,
                Button("file", "Открыть файл", "folder", win.open_file),
                Button("demo", "Попробовать демо", "flask", win.scenarios),
                None,
            )
        )
    elif key == "monitor":
        body = panel(win, root, "Показания во времени", True)
        if ctx.kind == "monitor" and metadata(ctx.record).get("trace"):
            from .adapter_card import shortcut
            from .telemetry import overview

            body.addWidget(shortcut(win))
            body.addWidget(
                Button(
                    "trace", "График записи", "chart", lambda: trace(win, ctx.record)
                )
            )

            from .log_preview import button
            from .review import toolbar

            body.addWidget(paragraph(make(check_from_row(ctx.record)).explanation))
            body.addWidget(button(win, lambda: check_from_row(ctx.record)))
            body.addLayout(toolbar(win, ctx.sid))
            overview(body, win.theme, ctx.record, metadata(ctx.record))
        else:
            body.addWidget(
                paragraph(
                    "В выбранной проверке нет ряда измерений. Для новой записи проверьте адаптер и выберите датчики и длительность от 1 до 600 секунд. Затем нажмите «Запись»."
                )
            )
            if ctx.study:
                body.addWidget(
                    Button(
                        "values",
                        "Показания проверки",
                        "diag",
                        lambda: win.diagnose(ctx.study, "values"),
                    )
                )
        body.addWidget(
            Button(
                "importTrace",
                "Открыть ряд из файла",
                "folder",
                lambda: import_series(win),
            )
        )
    elif ctx.sid is None:
        root.body.addWidget(
            notice(
                win.theme,
                "Подключите автомобиль, чтобы проверить доступные функции. Можно также открыть запись в истории.",
                "sky",
                "info",
            )
        )
    else:
        render_capabilities(win, root, ctx)
    if key == "tune":
        from .adapter_card import shortcut
        from .catalog import launch

        root.body.insertWidget(1, shortcut(win))
        root.body.insertWidget(2, launch(win))
    root.body.addLayout(
        buttons(
            win,
            Button("history", "История", "clock", lambda: win.navigate("history")),
            Button(
                "library",
                "Учебная библиотека",
                "folder",
                lambda: win.library(key),
                mode="link",
            ),
            None,
        )
    )
    root.body.addStretch()
    return root


def render_capabilities(win, root, ctx):
    info = metadata(ctx.record)
    result = ctx.study.result if ctx.study else None
    protocol = result.protocol if result else ctx.record["protocol"]
    text = PROTOCOLS.get(protocol, "Протокол неизвестен")
    if ctx.kind == "supported" and (
        not isinstance(info.get("events"), list)
        or not any(
            isinstance(b, dict) and b.get("address")
            for e in info["events"]
            if isinstance(e, dict)
            and e.get("request") == "0100"
            and e.get("status") == "ok"
            and isinstance(e.get("blocks"), list)
            for b in e["blocks"]
        )
    ):
        text = "Линия обмена не подтверждена. Нет проверенного адреса блока."
    text += " · Справочник возможностей при чтении " + str(
        info.get("catalog") or "не указан"
    )
    if ctx.kind == "monitor":
        text += " · Последнее полученное значение каждого параметра"
    root.body.addWidget(paragraph(text))
    root.body.addWidget(
        notice(
            win.theme,
            "Фирменные функции пока не определены. Кузовная электроника и освещение не проверены. Доступность настроек неизвестна.",
            "amber",
            "info",
        )
    )
    record = ctx.record
    body = widget(column(gap=win.metrics.gap))
    body.body = body.layout()
    waiting = paragraph("Проверяем карты параметров…")
    root.body.addWidget(waiting)
    root.body.addWidget(body)

    def ready(rows, error):
        if win.active is not root:
            return
        if error or not rows:
            waiting.setText(error or "Доступных карт параметров нет.")
            return
        waiting.hide()
        show_rows(win, body, rows)

    background(root, lambda: capabilities(result, record), ready)


def show_rows(win, root, rows):
    if any(c.state == "Не проверено" for c in rows):
        root.body.addWidget(
            paragraph(
                "Для продолжения откройте мастер, проверьте адаптер и отдельно подтвердите «Список параметров»."
            )
        )
    present(win, root, rows)
    root.body.addWidget(
        paragraph(
            "Марка и модель из паспорта не расширяют список запросов. Для нового чтения нужен совместимый адаптер USB ELM327."
        )
    )


def present(win, root, rows):
    search = W.QLineEdit()
    search.setObjectName("featureSearch")
    search.setPlaceholderText("Поиск по названию, PID или адресу блока")
    search.setAccessibleName(search.placeholderText())
    search.setClearButtonEnabled(True)
    search.setMaxLength(100)
    filters = select(
        "featureState",
        {
            "all": "Все состояния",
            "read": "Прочитано",
            "supported": "Поддерживается",
            "unchecked": "Не проверено",
            "undeclared": "Не заявлено блоком",
            "other": "Прочие ответы",
        },
        "all",
        "Состояние параметра",
    )
    if win.metrics.inner >= 620:
        filters.setMinimumWidth(255)
    count = paragraph("")
    count.setObjectName("featureCount")
    root.body.addLayout(buttons(win, search, filters, limit=620))
    root.body.addWidget(count)
    groups = []
    kinds = {
        "Прочитано": "read",
        "Заявлено блоком": "supported",
        "Не проверено": "unchecked",
        "Требуется проверка": "unchecked",
        "Не заявлено этим блоком": "undeclared",
    }
    for addr in dict.fromkeys(c.address for c in rows):
        body = panel(win, root, "OBD-II · " + addr)
        entries = []
        groups.append((body.parentWidget(), entries))
        for c in (item for item in rows if item.address == addr):
            title = paragraph(" · ".join(filter(None, (c.key, c.title))), 14, "text")
            title.setObjectName("feature:" + addr + ":" + c.key)
            state = paragraph(" · ".join(filter(None, (c.state, c.value))), 14, "text")
            state.setStyleSheet(
                "font-weight:600;color:"
                + (win.theme.mint if c.state == "Прочитано" else win.theme.text)
            )
            details = paragraph(f"Ответ {c.address} · {c.evidence}")
            details.hide()
            action = Button(
                "proof:" + addr + ":" + c.key,
                c.action,
                "info",
                lambda d=details: d.setVisible(d.isHidden()),
                mode="link",
                height=31,
            )
            action.setAccessibleName(f"{c.action} · {addr} · {title.text()}")
            action.setCheckable(True)
            rule = separator()
            content = (
                row((title, 5), (state, 4), action)
                if win.metrics.inner > 631
                else column(title, state, action)
            )
            line = widget(column(rule, content, details))
            body.addWidget(line)
            entries.append(
                (
                    line,
                    rule,
                    kinds.get(c.state, "other"),
                    f"{addr} {title.text()} {state.text()}".casefold(),
                )
            )

    def apply():
        query = search.text().casefold().split()
        selected = filters.currentData()
        found = 0
        for group, entries in groups:
            any_visible = False
            for line, rule, kind, text in entries:
                match = (
                    selected in ("all", kind)
                    or selected == "supported"
                    and kind == "read"
                ) and all(word in text for word in query)
                line.setVisible(match)
                rule.setVisible(any_visible)
                if match:
                    any_visible = True
                    found += 1
            group.setVisible(any_visible)
        count.setText(
            f"Показано {found} из {len(rows)}"
            if found
            else "Совпадений нет. Измените запрос или выберите все состояния."
        )

    search.textChanged.connect(apply)
    filters.currentIndexChanged.connect(apply)
    apply()
