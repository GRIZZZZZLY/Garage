"""Локальные вопросы по записи. Никакой передачи текста или обращения к машине."""

from PySide6 import QtWidgets as W
from garage.brief import answer
from .section import page, panel, buttons, split
from .overview import Entry
from garage.pids import PROTOCOLS
from .dialogs import select, paragraph
from .widgets import Button
from .history_forms import memo
from .reports import pair


def assistant(win, cards, records, sid):
    options = {r.session_id: r for r in records if r.result}
    if not options or (sid is not None and sid not in options):
        from .workspace import empty

        return empty(win, "assistant")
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
        {k: x.name + " · " + x.display_date for k, x in options.items()},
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
        info.addWidget(paragraph("В полученных ответах нет кодов."))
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
    output.setMinimumHeight(206)
    output.setObjectName("dialogue")
    field = W.QLineEdit()
    field.setObjectName("chat")
    field.setPlaceholderText("Вопрос по показаниям или коду")
    field.setMaxLength(300)

    def update():
        output.setMinimumHeight(280 if messages else 206)
        output.setPlainText(
            "\n\n".join(q + "\n" + a for q, a in messages)
            or "Выберите вопрос или введите свой. Помощник использует только данные этой проверки и сопоставимую историю."
        )
        output.verticalScrollBar().setValue(output.verticalScrollBar().maximum())
        note.setEnabled(bool(messages))

    def ask(text):
        text = text.strip()
        if text:
            messages.append((text, answer(item, text, before)))
            field.clear()
            update()

    def clear():
        messages.clear()
        update()

    def draft():
        memo(win, item, cards, (item.memo + "\n" + messages[-1][1]).strip())

    note = Button("noteChat", "В заметку", "edit", draft)
    area.addWidget(output)
    questions = [i.code for i in item.result.issues if i.code in ("P0301", "P0133")]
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
    area.addLayout(buttons(win, note, Button("clearChat", "Очистить", "trash", clear)))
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
