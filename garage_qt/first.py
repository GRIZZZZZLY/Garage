"""Вход и возможности одного сеанса. Разбор ответов остаётся в ядре."""

from garage.capabilities import capabilities, metadata
from garage.pids import PROTOCOLS
from .history_view import background
from .dialogs import paragraph, notice, separator
from .design import row, column
from .section import page, panel, buttons
from .study import stamp
from .widgets import Button, widget
from .monitor import trace, import_series

TITLES = {"diag": "Диагностика", "monitor": "Мониторинг", "tune": "Возможности"}
KINDS = {
    "basic": "Базовая проверка",
    "monitor": "Ряд измерений",
    "supported": "Список параметров",
}


def owner_page(win):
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
                "В выбранной записи нет базового снимка. Группы ошибок не проверены."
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

        body.addLayout(toolbar(win, ctx.sid if ctx.kind == "monitor" else None))
        body.addWidget(lookup_button(win))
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
            from .telemetry import overview

            body.addWidget(
                Button(
                    "trace", "График записи", "chart", lambda: trace(win, ctx.record)
                )
            )
            from .review import toolbar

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
        from .catalog import launch

        root.body.addWidget(launch(win))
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
    text += " · Справочник возможностей при чтении " + str(
        info.get("catalog") or "не указан"
    )
    if ctx.kind == "monitor":
        text += " · Последнее полученное значение каждого параметра"
    root.body.addWidget(paragraph(text))
    root.body.addWidget(
        notice(
            win.theme,
            "Фирменные функции пока не определены. Кузовная электроника и освещение не проверены. Для этого блока пока нет описания. Доступность настроек неизвестна. Сверяйте поддержку в описании новых версий Garage.",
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
    for addr in dict.fromkeys(c.address for c in rows):
        body = panel(win, root, "OBD-II · " + addr)
        for i, c in enumerate(item for item in rows if item.address == addr):
            if i:
                body.addWidget(separator())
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
            body.addLayout(
                row((title, 5), (state, 4), action)
                if win.metrics.inner > 631
                else column(title, state, action)
            )
            body.addWidget(details)
