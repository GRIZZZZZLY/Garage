"""Локальные вопросы по записи. Никакой передачи текста или обращения к машине."""

from PySide6 import QtWidgets as W, QtGui as G
from garage.brief import answer
from .section import session_title, page, panel, buttons, split
from .overview import Entry
from garage.pids import PROTOCOLS
from .dialogs import select, paragraph
from .widgets import Button
from .history_forms import memo
from .reports import pair
from .codebook import lookup_button


def assistant(win, cards, records, sid):
    options = {r.session_id: r for r in records if r.result}
    if not options or (sid is not None and sid not in options):
        from .workspace import empty

        root = empty(win, "assistant")
        root.body.insertWidget(1, lookup_button(win))
        return root
    item = options.get(sid) or next(iter(options.values()))
    sid = item.session_id
    before, _ = pair(win, item, records)

    def shop():
        win.shop = True
        win.extra("reports", sid=sid)

    root = page(
        win,
        "Помощник",
        "Ответы по выбранной записи · без сети",
        Button("report:shop", "Отчёт для сервиса", "file", shop),
    )
    choice = select(
        "context",
        {k: session_title(x) for k, x in options.items()},
        sid,
        "Проверка",
    )
    choice.currentIndexChanged.connect(
        lambda: win.extra("assistant", sid=choice.currentData())
    )
    choice.setFixedHeight(51)
    bounds = W.QVBoxLayout()
    bounds.setContentsMargins(0, 4, 0, 4)
    bounds.addWidget(choice)
    root.body.addLayout(bounds)
    left, right = split(win, root)
    area = panel(win, left, "Разбор проверки", True)
    info = panel(win, right, "Данные проверки")
    info.setSpacing(0)
    info.addWidget(lookup_button(win, item.result))
    width = (
        round((win.metrics.inner - 26) * 0.39)
        if win.metrics.inner >= 935
        else win.metrics.inner - 10
    )
    for i, issue in enumerate(item.result.issues):
        info.addWidget(
            Entry(
                win.metrics,
                width - 2 * (win.metrics.pad + 1),
                "issue:" + issue.code
                if i == 0
                else "ask:" + issue.code + ":" + issue.address,
                issue.title,
                issue.group + " · " + issue.address,
                "chip",
                "sky" if issue.request == "07" else "amber",
                lambda issue=issue: ask(issue.code),
                code=issue.code,
                divider=bool(i),
                top=7,
            )
        )
    if not item.result.issues:
        info.addWidget(
            paragraph(
                "В прочитанных группах кодов нет."
                if item.result.clean
                else "Чтение неполное. Наличие кодов неизвестно."
            )
        )
    info.addWidget(paragraph(PROTOCOLS.get(item.protocol, "Протокол неизвестен")))
    info.addWidget(
        paragraph(
            "Стоп-кадр · "
            + (
                ", ".join(i.code for i in item.result.issues if i.freeze)
                or "нет данных"
            )
        )
    )
    messages = win.chats.setdefault(sid, [])
    output = W.QPlainTextEdit()
    output.setReadOnly(True)
    output.setTabChangesFocus(True)
    output.setAccessibleName("Вопросы и объяснения по выбранной проверке")
    output.setMinimumHeight(206)
    output.setStyleSheet("font-size:14px;")
    output.setObjectName("dialogue")
    field = W.QLineEdit()
    field.setObjectName("chat")
    field.setPlaceholderText("Вопрос по показаниям или коду")
    field.setMaxLength(300)
    field.setAccessibleName("Вопрос по показаниям или коду")
    field.setText(win.questions.get(sid, ""))
    field.textChanged.connect(lambda value: win.questions.__setitem__(sid, value))

    def update():
        output.setMinimumHeight(280 if messages else 206)
        output.clear()
        if not messages:
            output.setPlainText(
                "Выберите вопрос или введите свой. Помощник отделяет ответы блоков от справки по кодам."
            )
        else:
            cursor = output.textCursor()

            def put(value, color, bold=False):
                style = G.QTextCharFormat()
                style.setForeground(G.QColor(color))
                style.setFontWeight(G.QFont.Bold if bold else G.QFont.Normal)
                cursor.insertText(value, style)

            for n, (question, reply) in enumerate(messages):
                source, *parts = reply.splitlines()
                if n:
                    put("\n\n", win.theme.text)
                latest = cursor.position()
                put(question + "\n", win.theme.amber, True)
                warning = source.startswith(
                    ("Проверка неполная", "Уточните", "Условия отличаются")
                )
                put(source, win.theme.amber if warning else win.theme.sub, warning)
                for line in parts:
                    important = line.startswith(
                        (
                            "Чтение неполное",
                            "Проверка неполная",
                            "Сверьте",
                            "Для оценки",
                            "Выберите",
                            "Сообщите",
                            "Посмотреть",
                            "Уточните",
                            "Один код",
                            "Гипотезы",
                            "Попросите проверить",
                        )
                    )
                    put(
                        ("\n\n" if important else "\n") + line,
                        win.theme.sky if important else win.theme.text,
                        important
                        or line.startswith(
                            (
                                *item.codes,
                                "Обнаружено в этой проверке",
                                "Показания блока",
                            )
                        ),
                    )
            cursor.setPosition(latest)
            output.setTextCursor(cursor)
            output.ensureCursorVisible()
        note.setEnabled(bool(messages) and item.origin != "file")
        undo.setVisible(bool(win.cleared_chats.get(sid)))
        clear_button.setEnabled(bool(messages))

    from garage.review import QUESTIONS
    from .review import saved_review, show_review

    def ask(text):
        text = text.strip()
        if text:
            q = next((x for x in QUESTIONS if x.casefold() == text.casefold()), None)
            reply = (
                saved_review(win, item, records)[0].text(question=q)
                if q
                else answer(item, text, before)
            )
            messages.append((text, reply))
            if field.text().strip() == text:
                field.clear()
            update()

    def clear():
        if messages:
            win.cleared_chats[sid] = messages.copy()
            messages.clear()
            update()

    def restore():
        messages[:0] = win.cleared_chats.pop(sid, [])
        update()

    def draft():
        question, reply = messages[-1]
        selected = output.textCursor().selectedText().replace("\u2029", "\n").strip()
        text = (item.memo + "\n" + (selected or reply)).strip()
        concise = not selected and len(text) > 800
        if concise:
            short = answer(item, question, before, concise=True)
            text = (item.memo + "\n" + short).strip()
        memo(win, item, cards, text, concise=concise)

    note = Button("noteChat", "В заметку", "edit", draft, width=177)
    note.setToolTip("Выделите часть переписки или добавьте последний ответ")

    def selection():
        note.setText(
            "Вставить фрагмент" if output.textCursor().hasSelection() else "В заметку"
        )
        note.setAccessibleName(note.text())

    output.selectionChanged.connect(selection)
    area.addWidget(output)
    questions = list(item.codes)[:2]
    area.addLayout(
        buttons(
            win,
            *[
                Button(
                    "ask:" + q, q, "", lambda q=q: ask(q), size=12, height=34, pad=10
                )
                for q in dict.fromkeys([*questions, "Показания", "Что изменилось?"])
            ],
            limit=520,
        )
    )
    area.addLayout(
        buttons(
            win,
            *[
                Button(
                    "ask:" + q, q, "", lambda q=q: ask(q), size=12, height=34, pad=10
                )
                for q in QUESTIONS[1:]
            ],
            Button(
                "analyse",
                "Разобрать эту проверку",
                "list",
                lambda: show_review(
                    win,
                    sid,
                    study=win.selection.study if item.origin == "file" else None,
                ),
                size=12,
                height=34,
                pad=10,
            ),
            limit=685,
        )
    )
    field.returnPressed.connect(lambda: ask(field.text()))
    area.addLayout(
        buttons(
            win,
            field,
            Button(
                "prompt", "Спросить", "send", lambda: ask(field.text()), mode="prime"
            ),
        )
    )
    clear_button = Button("clearChat", "Очистить", "trash", clear)
    undo = Button("undoChat", "Вернуть переписку", "reset", restore, mode="link")
    area.addLayout(buttons(win, note, clear_button))
    area.addWidget(undo)
    info.addWidget(
        paragraph(
            "Гипотезы требуют проверки. Вопросы не сохраняются после закрытия Garage."
        )
    )
    update()
    if win.pending_question:
        ask(win.pending_question)
        win.pending_question = ""
    root.body.addStretch()
    return root
