"""Представление владельца. Состояние проверки принадлежит общему окну."""

import re

from PySide6 import QtCore as C

from garage import diagnostic_log, review

from . import log_preview
from .codebook import lookup_button
from .dialogs import paragraph, select
from .section import buttons, page, panel, split
from .study import Study
from .widgets import Button


def preference(settings):
    mode = settings.value("viewMode")
    if mode is not None:
        return mode == "expert"
    size = settings.value("windowSize")
    return (isinstance(size, C.QSize) and size.isValid()) or any(
        settings.contains(k)
        for k in ("privacyPref", "prefMethod", "fromZero", "dense", "uiScale", "smooth")
    )


def mode_box(win, key):
    box = select(
        key,
        {"owner": "Обычный", "expert": "Экспертный"},
        "expert" if win.expert else "owner",
        "Режим просмотра · Ctrl+M",
    )
    box.setToolTip("Переключить представление · Ctrl+M")
    box.setFixedHeight(38)
    box.currentIndexChanged.connect(lambda: win.set_mode(box.currentData() == "expert"))
    return box


def plain(text):
    return re.sub(
        r"^(?:Блок )?(?:7E[89A-F]|18DAF1[0-9A-F]{2}|[A-F0-9]{2})(?:/(?:03|07|0A))? · ",
        "",
        text,
    )


def owner_result(r, out, *, compact=False):
    if r.kind == "monitor" or not r.result:
        return diagnostic_log.summary(r), [
            plain(x) for x in out.facts + out.limits if "групп кодов" not in x
        ]
    headline = diagnostic_log.summary(r, list_codes=not compact)
    lines = []
    for i in () if compact else r.result.issues:
        name = (
            i.title
            if i.definition.kind != "unknown"
            else "Подтверждённой расшифровки для этого блока пока нет"
        )
        lines.append(i.code + " · " + name + " · " + i.group)
    if r.result.issues:
        lines.append(
            "По одному коду нельзя установить причину или выбрать деталь для замены."
        )
    for b in r.result.blocks:
        for q, title in diagnostic_log.obd.CODES.items():
            f = b.get(q)
            if f.status not in ("ok", "empty"):
                lines.append(f"Не удалось проверить группу «{title}». {f.text}.")
    lines += [
        plain(x)
        for x in out.facts
        if not x.startswith(
            ("Прочитано групп", "Получены коды", "В полученных группах")
        )
    ]
    lines += [plain(x) for x in out.limits]
    if out.reason:
        lines.append(out.reason)
    lines.extend(out.changes)
    return headline, list(dict.fromkeys(lines))


def purpose(win):
    goal = select("purpose", review.GOALS, win.review_goal, "Цель диагностики")
    complaint = select(
        "ownerSymptom",
        {"": "Выберите симптом", **{k: v[0] for k, v in review.SYMPTOMS.items()}},
        win.review_symptom,
        "Что вы заметили?",
    )

    def apply():
        win.review_goal = goal.currentData()
        complaint.setVisible(win.review_goal == "symptom")
        win.review_symptom = (
            complaint.currentData() if win.review_goal == "symptom" else ""
        )

    goal.currentIndexChanged.connect(apply)
    complaint.currentIndexChanged.connect(apply)
    apply()
    return buttons(win, goal, complaint)


def overview(win):
    from .overview import Hero
    from .review import toolbar

    current = (
        win.diagnosis[0] if win.diagnosis else Study.demo(win) if win.demo else None
    )
    if not current:
        root = page(
            win,
            "Обзор",
            "Демонстрация · учебные данные"
            if win.in_demo
            else "Локальная диагностика · без подключения",
        )
        root.modern = True
        root.hero = Hero(win, win.metrics)
        root.body.addWidget(root.hero)
        if not win.in_demo:
            tools = panel(win, root, "Цель проверки", True)
            tools.addLayout(purpose(win))
            if win.last:
                tools.addWidget(
                    paragraph(
                        "Последняя проверка · "
                        + win.last.stamp
                        + " · "
                        + win.last.state
                    )
                )
                tools.addWidget(
                    Button(
                        "last",
                        "Открыть сохранённое",
                        "clock",
                        lambda: win.open_record(win.last),
                    )
                )
            elif win.log_error:
                tools.addWidget(paragraph(win.log_error))
            tools.addLayout(
                buttons(
                    win,
                    Button(
                        "tryDemo",
                        "Попробовать без машины",
                        "flask",
                        win.scenarios,
                        mode="link",
                    ),
                    lookup_button(win),
                    None,
                )
            )
            tools.addWidget(
                paragraph(
                    "В меню «Обычный» наверху можно открыть экспертный режим. Переключение доступно и по Ctrl+M."
                )
            )
        else:
            root.body.addWidget(
                Button("exitDemo", "Выйти из демо", "x", win.leave_demo)
            )
        root.body.addStretch()
        return root
    r = log_preview.item_for(win, current)
    if win.page == "home" and win.demo:
        root = page(win, "Обзор", "Демонстрация · учебные данные")
        root.modern = True
        root.session_id = r.session_id
        root.hero = Hero(win, win.metrics)
        root.body.addWidget(root.hero)
        left, right = split(win, root)
        summary = panel(win, left, "Последняя проверка", True)
        summary.addWidget(paragraph(r.display_date, 13))
        summary.addWidget(paragraph(diagnostic_log.summary(r), 16, "text"))
        summary.addWidget(
            Button(
                "openResult", "Открыть результат", "diag", lambda: win.navigate("diag")
            )
        )
        links = panel(win, right, "Журнал автомобиля", True)
        links.addWidget(
            Button(
                "historyShortcut",
                "История проверок",
                "clock",
                lambda: win.navigate("history"),
            )
        )
        links.addWidget(
            Button("careShortcut", "Обслуживание", "tool", lambda: win.navigate("care"))
        )
        root.body.addStretch()
        return root
    root = page(
        win,
        "Результат проверки",
        ("Учебные данные · " if win.in_demo else "") + r.name + " · " + current.caption,
    )
    root.modern = True
    root.session_id = r.session_id
    left, right = split(win, root)
    analysis = review.analyse(
        r, review.Context(win.review_goal, symptom=win.review_symptom)
    )
    head, lines = owner_result(r, analysis, compact=True)
    facts = panel(win, left, "Что удалось проверить", True)
    title = paragraph(head, 18, "hot" if analysis.gaps else "text")
    title.setObjectName("ownerHeading")
    facts.addWidget(title)
    from .design import column
    from .diagnostic_widgets import issue_dialog

    issues = r.result.issues if r.result else ()
    for i in issues:
        name = (
            i.title
            if i.definition.kind != "unknown"
            else "Для этого блока пока нет подтверждённого описания"
        )
        action = Button(
            "issue:" + i.code,
            i.code + " · " + i.group,
            "right",
            lambda a=i: issue_dialog(win, current, a),
            mode="link",
            height=33,
        )
        action.setAccessibleName(f"{i.code} · {name} · {i.group}")
        facts.addLayout(column(action, paragraph(name, 15, "text"), gap=0))
    for text in lines:
        facts.addWidget(paragraph(text, 14, "text"))
    step = analysis.step
    if step == "Сверьте ответы блоков и условия проверки." and issues:
        step = "Откройте код, чтобы узнать его значение и что стоит проверить."
    facts.addWidget(paragraph("Следующий шаг · " + step, 14, "sky"))

    def detail():
        if win.page == "home":
            win.navigate("diag")
        win.show_details(True)

    facts.addWidget(
        Button(
            "technical",
            "Посмотреть, что не прочитано" if analysis.gaps else "Все подробности",
            "list",
            detail,
            mode="prime",
        )
    )
    tools = panel(win, right, "Разобрать результат", True)
    tools.addLayout(toolbar(win, r.session_id, current, narrow=True))

    def report(shop):
        win.shop = shop
        win.extra("reports", sid=r.session_id)

    tools.addLayout(
        buttons(
            win,
            Button("ownerPdf", "Для меня", "file", lambda: report(False)),
            Button("shopPdf", "Для сервиса", "file", lambda: report(True)),
            limit=1080,
        )
    )
    if r.origin == "journal":
        from .adapter_card import shortcut

        tools.addWidget(shortcut(win))
    tools.addWidget(log_preview.button(win, lambda: r))
    tools.addWidget(lookup_button(win, r.result))
    if win.return_details:
        key, sid, car = win.return_details
        if sid in (None, r.session_id):

            def back():
                win.return_details = None
                win.set_mode(True)
                win.extra(key, sid=sid, vehicle=car)

            tools.addWidget(
                Button("backDetails", "Вернуться к подробностям", "right", back)
            )
    tools.addWidget(
        Button("exitDemo", "Выйти из демо", "x", win.leave_demo)
        if win.in_demo
        else Button("primary", "Новая проверка", "plug", win.open_usb)
    )
    root.body.addStretch()
    return root
