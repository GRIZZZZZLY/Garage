"""Записи об обслуживании. В демо используется только книжка модели."""

from decimal import Decimal
from PySide6 import QtWidgets as W
from garage.service import CATEGORIES, parse
from garage.history import compatible
from garage.usb import UsbError
from .dialogs import Dialog, paragraph, select
from .widgets import Button
from .section import page, form, field, panel, split, buttons, tabs
from .design import column, row
from .history_forms import compare
from .history_view import card_options
from .overview import Entry, Reminder


def edit(win, book, vehicle, car, key=None, repeat=False):
    old = book.entries(vehicle).get(key)
    title = (
        "Повторить работу"
        if repeat
        else "Изменить работу"
        if old
        else "Добавить работу"
    )
    name, a = field("title", "Название работы", old.name if old else "", 70)
    name.setPlaceholderText("Например, замена масла")
    day, b = field(
        "day",
        "Дата · ГГГГ-ММ-ДД",
        old.day if old and not repeat else book.today.isoformat(),
    )
    km, c = field("km", "Пробег, км", old.km if old and not repeat else car.km or "")
    cost, d = field(
        "cost", "Стоимость, ₽", str(Decimal(old.cents) / 100) if old else "0"
    )
    interval, e = field(
        "interval", "Интервал, км", old.interval if old and old.interval else ""
    )
    due, f = field("due", "Следующая дата", old.next_day if old and not repeat else "")
    category = select(
        "category",
        {k: k for k in CATEGORIES},
        old.category if old else "ТО",
        "Категория работы",
    )
    note = W.QPlainTextEdit()
    note.setObjectName("note")
    note.setPlaceholderText("Примечание, до 500 знаков")
    note.setFixedHeight(82)
    note.setPlainText(old.note if old and not repeat else "")

    def save():
        job = parse(
            name.text(),
            day.text(),
            km.text(),
            category.currentText(),
            cost.text(),
            note.toPlainText(),
            interval.text(),
            due.text(),
        )
        book.save(vehicle, job, None if repeat else key, key if repeat else None)
        win.category = "Все"
        return lambda: win.extra("care", vehicle=vehicle)

    line = column if win.metrics.phone else row
    from .widgets import Ink

    details = column(
        a,
        line(column(Ink("Категория", 13, 20, bold=True), category, gap=6), b),
        line(c, d),
        Ink("Напомнить о следующей работе", 14, 23, bold=True),
        line(e, f),
        column(Ink("Заметка", 13, 20, bold=True), note, gap=6),
        paragraph(
            "Больший пробег обновит карточку. Для напоминания действует первый из заданных сроков.",
            height=32,
        ),
        gap=18,
    )
    form(win, title, details, save, 766, wide=True, width=127)


def choose_pair(win, vehicle, job, records):
    items = [x for x in records if x.vehicle_id == vehicle and x.result and x.time]
    candidates = []
    for after in items:
        for before in items:
            if before.started[:10] <= job.day <= after.started[:10]:
                for b in after.result.blocks:
                    if compatible(before, after, b.address):
                        candidates.append((before, after, b.address))
    if not candidates:
        win.show_sheet(
            "До и после работы", "Нет сопоставимых проверок с обеих сторон даты работы."
        )
        return
    dlg = Dialog(win, "Сравнить до и после", wide=True)
    choice = select(
        "pair",
        {
            i: x.display_date + " → " + y.display_date + " · " + a
            for i, (x, y, a) in enumerate(candidates)
        },
        0,
        "Проверки",
    )

    def show():
        x, y, a = candidates[choice.currentData()]
        compare(win, y, [x], a, x.session_id)

    body = column(
        paragraph(
            "Дата работы · "
            + job.day
            + ". Сверьте время вручную. Совпадение дат не подтверждает результат ремонта.",
            height=52,
        ),
        choice,
    )
    dlg.footer(body, "compareJob", "Сравнить", "compare", show, 149)
    dlg.present(body, 330)


def job_details(win, cards, records, book, vehicle, key):
    job = book.entries(vehicle)[key]

    def refresh():
        win.extra("care", vehicle=vehicle)

    def erase():
        def remove():
            try:
                book.save(vehicle, None, key)
            except (ValueError, UsbError) as exc:
                win.notify(str(exc))
                return
            refresh()

        win.show_sheet(
            "Удалить работу?", job.summary(), ("removeJob", "Удалить", remove)
        )

    def compare_job():
        choose_pair(win, vehicle, job, records)

    actions = [
        ("care", "Журнал работ", refresh),
        ("editJob", "Изменить", lambda: edit(win, book, vehicle, cards[vehicle], key)),
        ("compareJob", "Сравнить до и после", compare_job),
        ("delJob", "Удалить", erase),
    ]
    if not job.closed:
        actions.insert(
            2,
            (
                "complete",
                "Выполнить повторно",
                lambda: edit(win, book, vehicle, cards[vehicle], key, True),
            ),
        )
    win.show_sheet(
        job.name,
        "\n".join(
            (
                cards[vehicle].name,
                job.summary(),
                job.remaining(cards[vehicle].km, book.today)[0],
                job.note,
            )
        ),
        *actions,
    )


def service(win, cards, records, book, vehicle):
    if not cards:
        root = page(
            win,
            "Обслуживание",
            "Сначала добавьте автомобиль в истории.",
            Button("history", "История", "clock", lambda: win.navigate("history")),
        )
        root.body.addStretch()
        return root
    if vehicle not in cards:
        if win.target_sid is not None or (
            win.in_demo and win.demo and not win.demo.vehicle_id
        ):
            root = page(
                win,
                "Обслуживание",
                "Привяжите проверку к машине в истории.",
                Button("history", "История", "clock", lambda: win.navigate("history")),
            )
            root.body.addStretch()
            return root
        vehicle = next(iter(cards))
    car = cards[vehicle]
    root = page(
        win,
        "Обслуживание",
        "Сервисная книжка и расходы",
        Button(
            "newJob",
            "Добавить работу",
            "add",
            lambda: edit(win, book, vehicle, car),
            mode="prime",
        ),
    )
    choice = select("carService", card_options(cards), vehicle, "Автомобиль")
    choice.currentIndexChanged.connect(
        lambda: win.extra("care", vehicle=choice.currentData())
    )
    jobs = book.entries(vehicle)
    selected = {k: j for k, j in jobs.items() if win.category in ("Все", j.category)}
    total = sum(j.cents for j in selected.values())
    options = {"Все": "Все категории"}
    for cat in CATEGORIES:
        options[cat] = (
            cat
            + " · "
            + str(
                sum(j.cents for j in jobs.values() if j.category == cat) / Decimal(100)
            )
            + " ₽"
        )

    def filter_by(k):
        win.category = k
        win.extra("care", vehicle=vehicle)

    if win.metrics.inner >= 760:
        keys = [
            "Все",
            *(
                k
                for k in CATEGORIES
                if k != "Расходники"
                or k == win.category
                or any(j.category == k for j in jobs.values())
            ),
        ]
        widths = {
            "Все": 104,
            "ТО": 49,
            "Ремонт": 81,
            "Шины": 69,
            "Другое": 69,
            "Расходники": 110,
        }
        group = tabs(
            win,
            *[
                Button(
                    "cat:" + k,
                    "Все работы" if k == "Все" else k,
                    "",
                    lambda k=k: filter_by(k),
                    mode="plain" if win.category == k else "ghost",
                    width=widths[k],
                    height=37,
                )
                for k in keys
            ],
        )
        choice.setFixedWidth(min(228, win.metrics.inner - group.width() - 26))
        choice.setToolTip(choice.currentText())
        root.body.addLayout(row(group, None, choice))
    else:
        category = select("cat", options, win.category, "Категория")
        category.currentIndexChanged.connect(lambda: filter_by(category.currentData()))
        root.body.addLayout(buttons(win, choice, category))
    left, right = split(win, root)
    width = (
        round((win.metrics.inner - 26) * 0.609)
        if win.metrics.inner >= 935
        else win.metrics.inner - 10
    )
    body = panel(win, left, "История работ · " + str(len(selected)), True)
    body.setSpacing(6)
    if not selected:
        body.addWidget(paragraph("Работ в этой категории пока нет."))
    for i, (key, j) in enumerate(selected.items()):
        text = j.remaining(car.km, book.today)[0]
        body.addWidget(
            Entry(
                win.metrics,
                width - 2 * (win.metrics.pad + 1),
                "job:" + str(key),
                j.name,
                f"{j.day} · {j.km} км · {j.cost} · {text}",
                "tool",
                "amber",
                lambda k=key: job_details(win, cards, records, book, vehicle, k),
                divider=bool(i),
                top=11,
                bottom=11,
            )
        )
    budget = panel(win, left, "Расходы · " + str(Decimal(total) / 100) + " ₽")
    for cat in CATEGORIES:
        cost = sum(j.cents for j in selected.values() if j.category == cat)
        if not any(j.category == cat for j in selected.values()):
            continue
        budget.addWidget(paragraph(options[cat], 14, "text", 22))
        bar = W.QProgressBar()
        bar.setTextVisible(False)
        bar.setRange(0, 1000)
        bar.setValue(round(cost * 1000 / max(total, 1)))
        bar.setFixedHeight(6)
        bar.setStyleSheet(
            f"QProgressBar{{background:{win.theme.stroke};border-radius:3px}}QProgressBar::chunk{{background:{win.theme.amber if cat == 'ТО' else win.theme.mint};border-radius:3px}}"
        )
        budget.addWidget(bar)
    if not selected:
        budget.addWidget(paragraph("Нет расходов по этому фильтру."))
    due = panel(win, right, "Напоминания")
    jobs = book.scheduled(vehicle, car.km)
    for k, j in jobs:
        due.addWidget(
            Reminder(
                win,
                k,
                j,
                book=book,
                car=car,
                action=lambda k=k: job_details(win, cards, records, book, vehicle, k),
            )
        )
        due.addSpacing(15)
    if not jobs:
        due.addWidget(paragraph("Плановых работ нет."))
    from .dialogs import notice

    right.body.addWidget(
        notice(
            win.theme,
            "Уведомления за 1 000 км или 30 дней. Интервалы задаёт владелец. Напоминания видны только в Garage.",
            "sub",
            "info",
            94,
        )
    )
    root.body.addStretch()
    return root


def alerts(win, cards, records, book):
    dlg = Dialog(win, "Напоминания")
    body = column()
    for i, (key, v, job, text) in enumerate(book.reminders(cards)):
        body.addWidget(
            dlg.entry(
                "notify" if i == 0 else f"notify:{key}",
                cards[v].name + " · " + job.name,
                text,
                "cal",
                "amber",
                lambda k=key, v=v: job_details(win, cards, records, book, v, k),
                compact=True,
            )
        )
    if not body.count():
        body.addWidget(paragraph("Новых напоминаний для автомобиля нет.", height=50))
        body.addWidget(
            dlg.action("care", "К обслуживанию", "tool", lambda: win.extra("care"))
        )
    dlg.present(body, min(620, 107 + max(83, body.count() * 83)))
