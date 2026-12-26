"""Записи об обслуживании. В демо используется только книжка модели."""

from decimal import Decimal
from PySide6 import QtWidgets as W, QtCore as C
from garage.service import CATEGORIES, parse
from garage.history import compatible
from garage.usb import UsbError
from .dialogs import Dialog, paragraph, select
from .widgets import Button
from .section import page, form, field, panel, split, buttons, tabs
from .design import column, row, CheckBox
from .history_forms import compare
from .history_view import card_options
from .overview import Entry, Reminder


def money(cents):
    return f"{Decimal(cents) / 100:,.2f}".replace(",", " ").replace(".", ",") + " ₽"


def date_field(key, name, value):
    day = W.QDateEdit()
    day.setObjectName(key)
    day.setAccessibleName(name)
    day.setLocale(C.QLocale("ru_RU"))
    day.setDateRange(C.QDate(1, 1, 1), C.QDate(9999, 12, 31))
    day.setDate(C.QDate.fromString(value, C.Qt.ISODate))
    day.setDisplayFormat("dd.MM.yyyy")
    day.setCalendarPopup(True)
    day.setFixedHeight(43)
    return day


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
    day = date_field(
        "day", "Дата работы", old.day if old and not repeat else book.today.isoformat()
    )
    b = column(paragraph("Дата работы", tone="text", height=20), day, gap=6)
    km, c = field("km", "Пробег, км", old.km if old and not repeat else car.km or "")
    cost, d = field(
        "cost", "Стоимость, ₽", str(Decimal(old.cents) / 100) if old else "0"
    )
    interval, e = field(
        "interval", "Интервал, км", old.interval if old and old.interval else ""
    )
    previous_due = old.next_day if old and not repeat else ""
    due = date_field("due", "Следующая дата", previous_due or book.today.isoformat())
    # Нижняя граница служит пустым значением. Не назначаем срок за владельца.
    due.setSpecialValueText("Выберите дату")

    def bounds():
        unset = due.date() == due.minimumDate()
        due.setMinimumDate(day.date())
        if unset:
            due.setDate(day.date())

    if not previous_due:
        due.setDate(day.date())
    bounds()
    day.dateChanged.connect(bounds)
    remind = CheckBox("По дате")
    remind.setObjectName("byDate")
    remind.setChecked(bool(previous_due))
    due.setEnabled(remind.isChecked())
    remind.toggled.connect(due.setEnabled)
    f = column(remind, due, gap=6)
    category = select(
        "category",
        {k: k for k in CATEGORIES},
        old.category if old else "ТО",
        "Категория работы",
    )
    note = W.QPlainTextEdit()
    note.setTabChangesFocus(True)
    note.setAccessibleName("Заметка о работе, до 500 знаков")
    note.setObjectName("note")
    note.setPlaceholderText("Примечание, до 500 знаков")
    note.setFixedHeight(82)
    note.setPlainText(old.note if old and not repeat else "")

    def save():
        if remind.isChecked() and due.date() <= day.date():
            raise UsbError("Выберите дату напоминания позже даты работы.")
        job = parse(
            name.text(),
            day.date().toString(C.Qt.ISODate),
            km.text(),
            category.currentText(),
            cost.text(),
            note.toPlainText(),
            interval.text(),
            due.date().toString(C.Qt.ISODate) if remind.isChecked() else "",
        )
        book.save(vehicle, job, None if repeat else key, key if repeat else None)
        win.category = "Все"
        win.spending_period = "all"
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
        from .history_forms import edit_card

        root = page(
            win,
            "Обслуживание",
            "Добавьте автомобиль, чтобы вести журнал работ, расходов и напоминаний.",
            Button("history", "История", "clock", lambda: win.navigate("history")),
        )
        root.body.addWidget(
            Button(
                "addServiceCar",
                "Добавить автомобиль",
                "car",
                lambda: edit_card(win),
                mode="prime",
            )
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

    def choose_car():
        win.category = "Все"
        win.spending_period = "all"
        win.extra("care", vehicle=choice.currentData())

    choice.currentIndexChanged.connect(choose_car)
    jobs = book.entries(vehicle)
    periods = {
        "all": "За всё время",
        "year": f"За {book.today.year} год",
        "month": book.today.strftime("За %m.%Y"),
    }
    period = select(
        "spendingPeriod", periods, win.spending_period, "Период работ и расходов"
    )

    def set_period():
        win.spending_period = period.currentData()
        win.extra("care", vehicle=vehicle)

    period.currentIndexChanged.connect(set_period)
    prefix = {
        "all": "",
        "year": book.today.isoformat()[:4],
        "month": book.today.isoformat()[:7],
    }[win.spending_period]
    jobs = {k: j for k, j in jobs.items() if j.day.startswith(prefix)}
    selected = {k: j for k, j in jobs.items() if win.category in ("Все", j.category)}
    total = sum(j.cents for j in selected.values())
    options = {"Все": "Все категории"}
    for cat in CATEGORIES:
        options[cat] = (
            cat
            + " · "
            + money(sum(j.cents for j in jobs.values() if j.category == cat))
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
    body.addWidget(period)
    if not selected:
        body.addWidget(paragraph("За выбранный период таких работ нет."))
    for i, (key, j) in enumerate(selected.items()):
        text = j.remaining(car.km, book.today)[0]
        body.addWidget(
            Entry(
                win.metrics,
                width - 2 * (win.metrics.pad + 1),
                "job:" + str(key),
                j.name,
                f"{'.'.join(reversed(j.day.split('-')))} · {j.km} км · {j.cost} · {text}",
                "tool",
                "amber",
                lambda k=key: job_details(win, cards, records, book, vehicle, k),
                divider=bool(i),
                top=11,
                bottom=11,
            )
        )
    budget = panel(win, left, "Расходы · " + money(total))
    for cat in CATEGORIES:
        cost = sum(j.cents for j in selected.values() if j.category == cat)
        if not any(j.category == cat for j in selected.values()):
            continue
        budget.addWidget(paragraph(options[cat], 14, "text", 22))
        bar = W.QProgressBar()
        bar.setAccessibleName(options[cat])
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
    due.addWidget(paragraph("По всем работам автомобиля, независимо от периода."))
    jobs = book.scheduled(vehicle, car.km)
    group = None
    for k, j in jobs:
        past = (j.due is not None and car.km is not None and j.due < car.km) or (
            j.next_day and j.next_day < book.today.isoformat()
        )
        title = (
            "Срок прошёл"
            if past
            else "Ближайшие работы"
            if j.remaining(car.km, book.today)[1]
            else "Позже"
        )
        if group != title:
            due.addWidget(paragraph(title, tone="text", height=28))
            group = title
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
            "Уведомления за 1 000 км или 30 дней. Интервалы задаёт владелец. Напоминания видны только в Garage Lab.",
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
