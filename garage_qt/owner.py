"""Представление владельца. Состояние проверки принадлежит общему окну."""

import re

from PySide6 import QtCore as C

from garage import conclusion, diagnostic_log, review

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
                        "Последняя сохранённая проверка · USB · "
                        + win.last.stamp
                        + " · "
                        + win.last.state
                    )
                )
                tools.addWidget(
                    Button(
                        "last",
                        "Открыть сохранённую проверку",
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
                        "Попробовать без автомобиля",
                        "flask",
                        win.scenarios,
                        mode="link",
                    ),
                    Button(
                        "homeCare",
                        "Открыть журнал обслуживания",
                        "tool",
                        lambda: win.extra("care"),
                        mode="link",
                    ),
                    lookup_button(win),
                    None,
                    limit=900,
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
        summary.addWidget(paragraph(conclusion.make(r).title, 16, "text"))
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
        (
            "Учебные данные · "
            if win.in_demo or r.source == "fixture"
            else "Программная модель · "
            if getattr(win, "adapter_model", False)
            else ""
        )
        + r.name
        + " · "
        + current.caption,
    )
    root.modern = True
    root.session_id = r.session_id
    left, right = split(win, root)
    analysis = review.analyse(
        r, review.Context(win.review_goal, symptom=win.review_symptom)
    )
    c = conclusion.make(r, analysis)
    from .diagnostic_widgets import issue_dialog
    from .history_forms import first_record
    from .dialogs import Dialog
    from .design import column

    def report(shop=False, short=False):
        if r.origin == "file" and current.origin == "trip":
            from .section import save_file
            from .reports import to_pdf, short_document
            from garage import brief

            html = (
                short_document(r) if short else brief.report(r, shop, analysis=analysis)
            )
            save_file(win, "Garage Lab.pdf", lambda path: to_pdf(path, html))
            return
        win.shop = shop
        win.short_report = short
        win.extra("reports", sid=r.session_id)

    def detail():
        if win.page == "home":
            win.navigate("diag")
        win.show_details(True)

    def missing():
        dlg = Dialog(win, "Что получить не удалось", wide=True)
        body = column(gap=10)
        for text in c.gaps:
            body.addWidget(paragraph(text, 14, "text"))
        dlg.footer(body, "done", "Понятно", "check", lambda: None, 132, cancel="Назад")
        dlg.present(body, 490)

    editable = r.origin == "journal" and r.binding != "private" and not win.private
    action = c.action
    if action == "first" and not editable:
        action = "history"

    def in_history():
        win.history_focus = r.session_id
        win.extra("history", sid=r.session_id, vehicle=r.vehicle_id)

    actions = {
        "first": (
            "Сохранить как первую проверку",
            "save",
            lambda: first_record(win, r),
        ),
        "history": (
            "Открыть в истории",
            "clock",
            in_history,
        ),
        "gaps": ("Посмотреть, чего не хватает", "list", missing),
        "shop": ("Сохранить отчёт для сервиса", "file", lambda: report(True)),
        "short": ("Краткое заключение", "file", lambda: report(short=True)),
        "help": ("Что проверить", "info", detail),
    }
    label, ic, fn = actions[action]
    top = panel(win, left, None, True)
    title = paragraph(c.title, 20, "amber" if c.partial or c.issues else "text")
    title.setObjectName("ownerHeading")
    title.setStyleSheet("font-weight:700;font-size:20px;")
    top.addWidget(title)
    top.addWidget(paragraph(c.explanation, 15, "text"))
    if c.issues:
        top.addWidget(
            paragraph(
                " · ".join(
                    f"{i.code} / {i.address} / {conclusion.STATUS[i.request]}"
                    for i in c.issues[:3]
                )
                + (f" · ещё {len(c.issues) - 3}" if len(c.issues) > 3 else ""),
                14,
                "amber",
            )
        )
    top.addWidget(paragraph(c.counts, 13))
    top.addWidget(
        Button(
            "firstAction" if action == "first" else "nextAction",
            label,
            ic,
            fn,
            mode="prime",
            size=13,
            pad=10,
        )
    )
    if not c.partial and not c.issues:
        top.addWidget(paragraph(conclusion.LIMIT, 13))
    if c.partial:
        top.addWidget(
            paragraph(
                "Проверка неполная. Учитывайте пропуски при сравнении.", 13, "amber"
            )
        )
    if c.issues:
        codes = panel(win, left, "Диагностические коды")
        for i in c.issues:
            name = conclusion.description(i)
            link = Button(
                "issue:" + i.code,
                f"{i.code} · {conclusion.STATUS[i.request]} · {i.address}",
                "right",
                lambda a=i: issue_dialog(win, current, a),
                mode="link",
                height=33,
                size=13,
                pad=5,
            )
            link.setAccessibleName(f"{i.code} · {name} · {i.group} · {i.address}")
            codes.addLayout(column(link, paragraph(name, 15, "text"), gap=0))
            if i.freeze:
                codes.addWidget(paragraph(f"Стоп-кадр {i.code} · {i.freeze}"))
    facts = panel(win, left, "Что удалось проверить")
    for block in c.blocks:
        facts.addWidget(paragraph("Блок " + block.address, 15, "sky"))
        facts.addWidget(paragraph("\n".join(block.rows), 14, "text"))
        if block.tests:
            facts.addWidget(
                paragraph(
                    "\n".join(f"{name} · {state}" for name, state in block.tests), 13
                )
            )
    if c.gaps and action != "gaps":
        facts.addWidget(
            Button("gaps", "Ограничения чтения", "list", missing, mode="link")
        )
    for text in c.limitations:
        if c.partial or c.issues or text != conclusion.LIMIT:
            facts.addWidget(paragraph(text, 13))
    facts.addWidget(Button("technical", "Все подробности", "list", detail))
    steps = panel(win, right, "Следующий шаг", True)
    step = c.step
    if win.review_goal == "repair" and not analysis.changes:
        step = "Сравните результаты с проверкой до ремонта. " + step
    if win.private and r.origin == "journal" and not r.vehicle_id:
        step = "Проверка сохранена без распознавания. Для сравнения нужна привязка к автомобилю."
    steps.addWidget(paragraph(step, 14, "text"))
    if editable and action != "first":
        steps.addWidget(
            Button(
                "firstAction",
                "Пробег и заметка" if r.vehicle_id else "Сохранить первую проверку",
                "save",
                lambda: first_record(win, r),
            )
        )
    tools = panel(win, right, "Разобрать результат")
    tools.addLayout(toolbar(win, r.session_id, current, narrow=True))
    if action != "short":
        tools.addWidget(
            Button("shortPdf", "Краткое заключение", "file", lambda: report(short=True))
        )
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
    if r.vehicle_id is not None and r.origin in ("demo", "journal"):
        care = panel(win, right, "Обслуживание")
        care.addWidget(
            paragraph("Когда автомобиль проходил последнее обслуживание?", 14, "text")
        )
        care.addWidget(
            Button(
                "serviceFirst",
                "Открыть журнал работ",
                "tool",
                lambda: win.extra("care", vehicle=r.vehicle_id),
            )
        )
        care.addWidget(
            Button(
                "skipService",
                "Заполнить позже",
                "clock",
                lambda: care.parentWidget().hide(),
                mode="link",
            )
        )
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
