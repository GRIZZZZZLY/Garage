"""Редактирование и сравнение конкретных проверок без обращения к транспорту."""

from PySide6 import QtCore as C, QtWidgets as W
from garage import history
from garage.obd import CODES
from garage.usb import UsbError
from .demo_data import PARAMETERS
from .design import column, label, row
from .diagnostic_widgets import table
from .dialogs import Dialog, frame, notice, pairs, paragraph, select
from .history_view import background, card_options, mileage
from .overview_data import METRICS, number
from .widgets import Ink, widget


def inputs(car=None, default="", *, manual=False):
    fields = {}

    def field(key, name, value, placeholder="", limit=45):
        item = fields[key] = W.QLineEdit()
        item.setAccessibleName(name)
        item.setObjectName(key)
        item.setPlaceholderText(placeholder)
        # В старой карточке название двигателя могло занимать до 80 символов.
        item.setMaxLength(max(limit, len(value)))
        item.setText(value)
        item.setFixedHeight(45)
        return column(Ink(name, 13, 20, bold=True), item, gap=7)

    body = column(
        field(
            "name",
            "Имя автомобиля",
            car.name if car else default,
            "Например, машина папы",
        ),
        field(
            "km",
            "Пробег, км",
            str(car.km) if car and car.km is not None else "",
            "Не указан",
        ),
        paragraph(
            "Имя, пробег, год и двигатель вводит владелец. Эти сведения не подтверждают комплектацию.",
            12,
            height=36,
        ),
        row(
            field("year", "Год выпуска", car.year if car else "", "Не указан"),
            field(
                "engine",
                "Двигатель",
                car.engine if car else "",
                "Не указан",
                80 if manual else 35,
            ),
            gap=16,
        ),
        gap=17,
    )

    if manual:
        body.addLayout(
            row(
                field("model", "Модель", car.model if car else "", "Не указана"),
                field("trim", "Комплектация", car.trim if car else "", "Не указана"),
            )
        )

    def values():
        km = fields["km"].text().strip()
        if km and (len(km) > 7 or not km.isascii() or not km.isdecimal()):
            raise UsbError("Пробег — целое число от 0 до 9 999 999 км.")
        return dict(
            name=fields["name"].text(),
            km=int(km) if km else None,
            year=fields["year"].text(),
            engine=fields["engine"].text(),
            **({k: fields[k].text() for k in ("model", "trim")} if manual else {}),
        )

    return body, values


def submit(dlg, body, save, *, sid=None, height=589, title="Сохранить", width=127):
    win = dlg.win
    demo = win.in_demo
    error = label("", "warn", True)
    error.hide()
    body = column(body, error, gap=0)

    def finished(value, message):
        if win.sheet is not dlg:
            return
        dlg.setEnabled(True)
        if message:
            error.setText(message)
            error.show()
            dlg.area.ensureWidgetVisible(error)
            return
        dlg.accept()
        if demo:
            if win.demo:
                win.demo = win.lab.record(win.demo.session)
            win.redraw(preserve=True)
        elif sid is not None:
            win.navigate("history")
            win.active.refresh(sid)
        else:
            win.navigate("history")

    def apply():
        if win.sheet is not dlg or demo != win.in_demo:
            return
        try:
            # Все значения виджетов забираем до перехода в рабочий поток.
            operation = save()
            if demo:
                finished(operation(), "")
            else:
                dlg.setEnabled(False)
                background(dlg, operation, finished)
        except UsbError as exc:
            finished(None, str(exc))

    dlg.footer(body, "save", title, "check", apply, width, validate=True)
    dlg.present(body, height)


def first_record(win, record):
    """Номер сеанса зафиксирован до фонового чтения. Без VIN и обмена."""
    if (
        win.sheet
        or win.in_demo
        or win.private
        or record.origin != "journal"
        or record.binding == "private"
    ):
        return
    ticket = win.selection.ticket

    def ready(value, error):
        if win.sheet or win.in_demo or win.private or ticket != win.selection.ticket:
            return
        if error:
            win.notify(error)
            return
        first_form(win, record, value[0])

    background(win, history.catalog, ready)


def first_form(win, r, cards):
    from .design import CheckBox

    bound = r.vehicle_id is not None
    dlg = Dialog(
        win, "Пробег и заметка" if bound else "Сохранить первую проверку", wide=True
    )
    options = card_options(cards)
    if not bound:
        options = {
            "new": "Создать карточку автомобиля",
            "none": "Оставить проверку без привязки",
            **options,
        }
    choice = select(
        "firstCar",
        options,
        r.vehicle_id if bound else "new",
        "Привязать к существующему автомобилю или создать карточку",
    )
    choice.setEnabled(not bound)

    def field(key, hint, limit=45):
        item = W.QLineEdit()
        item.setAccessibleName(hint)
        item.setPlaceholderText(hint)
        item.setObjectName(key)
        item.setMaxLength(limit)
        item.setFixedHeight(39)
        return item

    name = field("name", "Название автомобиля")
    make = field("make", "Марка")
    model = field("model", "Модель")
    year = field("year", "Год выпуска", 4)
    engine = field("engine", "Двигатель", 80)
    km = field("km", "Неизвестен")
    if r.km is not None:
        km.setText(str(r.km))
    memo = W.QPlainTextEdit()
    memo.setObjectName("memo")
    memo.setTabChangesFocus(True)
    memo.setAccessibleName("Заметка владельца")
    memo.setPlaceholderText("До 800 знаков, без VIN и личных данных")
    memo.setPlainText(r.memo)
    memo.setFixedHeight(79)

    def named(field):
        return column(paragraph(field.accessibleName(), 12), field, gap=3)

    extra = widget(
        column(
            named(name),
            row(named(make), named(model)),
            row(named(year), named(engine)),
            gap=6,
        )
    )
    extra.setVisible(not bound)
    error = label("", "warn", True)
    confirm = CheckBox("Подтверждаю этот пробег")
    confirm.setObjectName("confirmKm")
    error.hide()
    confirm.hide()

    def reset():
        extra.setVisible(choice.currentData() == "new")
        confirm.setChecked(False)
        confirm.hide()
        error.hide()

    km.textChanged.connect(reset)
    choice.currentIndexChanged.connect(reset)
    body = column(
        paragraph(
            f"Проверка № {r.session_id} уже в истории. Это точка для сравнения, а не подтверждение исправности.",
            14,
            "text",
        ),
        paragraph(
            "Автомобиль · выберите карточку по номеру" if not bound else "Автомобиль"
        ),
        choice,
        extra,
        paragraph("Пробег на дату проверки, км · вручную"),
        km,
        paragraph("Заметка владельца"),
        memo,
        error,
        confirm,
        gap=8,
    )

    def finish(_, message):
        if win.sheet is not dlg:
            return
        dlg.setEnabled(True)
        if message:
            error.setText(message)
            error.show()
            confirm.setVisible(message == history.MILEAGE_WARNING)
            dlg.area.ensureWidgetVisible(error)
            return
        dlg.accept()
        win.open_session(r.session_id)

    def save():
        value = km.text().strip()
        if value and (len(value) > 7 or not value.isascii() or not value.isdecimal()):
            finish(None, "Пробег — целое число от 0 до 9 999 999 км.")
            return
        key = choice.currentData()
        data = dict(
            km=int(value) if value else None,
            memo=memo.toPlainText(),
            confirm=confirm.isChecked(),
        )
        if key == "new":
            data["new"] = dict(
                name=name.text(),
                make=make.text(),
                model=model.text(),
                year=year.text(),
                engine=engine.text(),
            )
        elif key != "none":
            data["vehicle_id"] = key
        dlg.setEnabled(False)
        background(dlg, lambda: history.save_first(r, **data), finish)

    dlg.footer(
        body,
        "saveFirst",
        "Сохранить",
        "check",
        save,
        134,
        cancel="Заполнить позже",
        validate=True,
    )
    dlg.present(body, 700)


def edit_card(win, car=None):
    if win.sheet:
        return
    dlg = Dialog(win, "Карточка автомобиля" if car else "Новый автомобиль")
    fields, values = inputs(car, manual=not win.in_demo)
    body = column(
        fields,
        notice(
            win.theme,
            "Изменение текущего пробега не переписывает старые проверки.",
            "sub",
            "info",
            71,
        ),
        gap=17,
    )
    target = win.lab if win.in_demo else history

    def save():
        data = values()
        return lambda: target.save_card(car.vehicle_id if car else None, **data)

    submit(dlg, body, save, height=589 if win.in_demo else 704)


def manage(win, car, page):
    dlg = Dialog(win, car.name)
    mode = (
        "VIN •••• " + car.suffix
        if car.suffix
        else "Локальное распознавание VIN"
        if car.recognized
        else "Ручная подпись"
        if car.legacy
        else "Вручную"
    )

    dates = dict(car.edits)

    def owner_field(key, value):
        if not value and value != 0:
            return "Не указано"
        if win.in_demo:
            return str(value)
        changed = dates.get(key)
        return str(value) + (
            " · вручную " + changed[:10] if changed else " · дата неизвестна"
        )

    def filter_car():
        page.filter.setCurrentIndex(page.filter.findData(car.vehicle_id))
        win.scroll.verticalScrollBar().setValue(0)

    body = column(
        pairs(
            [
                ("Идентификация", mode),
                (
                    "Пробег",
                    owner_field("km", mileage(car.km))
                    if car.km is not None
                    else "Не указан",
                ),
                ("Год", owner_field("year", car.year)),
                ("Двигатель", owner_field("engine", car.engine)),
                *(
                    []
                    if win.in_demo
                    else [
                        ("Модель", owner_field("model", car.model)),
                        ("Комплектация", owner_field("trim", car.trim)),
                        ("Поля карточки", "Введены вручную"),
                    ]
                ),
            ],
            dlg.narrow,
        ),
        dlg.action(
            "editVehicle", "Изменить карточку", "edit", lambda: edit_card(win, car)
        ),
        dlg.action("filterCar", "История проверок", "clock", filter_car),
        gap=17,
    )
    if not win.in_demo:
        from .passport import show

        sid = next(
            (
                x.session_id
                for x in page.records
                if x.vehicle_id == car.vehicle_id and x.kind == "basic"
            ),
            None,
        )
        body.insertWidget(
            1,
            dlg.action(
                "passport",
                "Паспорт автомобиля",
                "car",
                lambda: show(win, sid, car.vehicle_id),
            ),
        )
    if car.recognized:
        from garage.identity import forget

        def ask():
            win.show_sheet(
                "Забыть VIN?",
                "Проверки останутся в истории. При следующем чтении машина не будет распознана.",
                (
                    "forgetYes",
                    "Забыть",
                    lambda: background(
                        page,
                        lambda: forget(car.vehicle_id),
                        lambda _, err: (
                            win.notify(err) if err else win.navigate("history")
                        ),
                    ),
                ),
            )

        body.addWidget(dlg.action("forget", "Забыть VIN", "reset", ask))
    dlg.present(body, (475 if car.recognized else 406) + (0 if win.in_demo else 170))


def assign(win, record, cards):
    if win.sheet or record.binding == "private":
        return
    sid = record.session_id
    target = win.lab if win.in_demo else history
    fresh = record.binding == "fresh"
    dlg = Dialog(win, "Новый автомобиль" if fresh else "Привязка проверки")
    fields, values = inputs(default=f"Автомобиль № {len(cards) + 1}" if fresh else "")
    choice = None
    if fresh:
        body = column(
            notice(
                win.theme,
                "Прочитан новый учебный VIN •••• 6712. Имя останется в демо до закрытия Garage Lab. Данные можно заполнить позже.",
                "mint",
                "car",
                72,
            ),
            fields,
            gap=17,
        )
    else:
        options = {"": "Без привязки"}
        options.update(card_options(cards))
        options["new"] = "Создать карточку…"
        choice = select("assignCar", options, record.vehicle_id or "", "Автомобиль")
        extra = widget(fields)
        extra.hide()

        def toggle():
            new = choice.currentData() == "new"
            extra.setVisible(new)
            size = min(715 if new else 373, round(win.height() * 0.9))
            dlg.resize(dlg.width(), size)
            dlg.move(
                win.mapToGlobal(
                    C.QPoint(
                        (win.width() - dlg.width()) // 2, (win.height() - size) // 2
                    )
                )
            )

        choice.currentIndexChanged.connect(toggle)
        body = column(
            notice(
                win.theme,
                "Выбор касается только этой записи. Следующий сеанс без VIN останется отдельным. Сверьте автомобиль перед сохранением.",
                "amber",
                "link",
                88,
            ),
            column(Ink("Автомобиль", 13, 19, bold=True), choice),
            extra,
            gap=17,
        )

    def save():
        key = "new" if choice is None else choice.currentData()
        if key == "new":
            data = values()
            return lambda: target.bind(sid, new=data)
        return lambda: target.bind(sid, key or None)

    submit(
        dlg,
        body,
        save,
        sid=sid,
        height=589 if fresh else 373,
        title="Сохранить имя" if fresh else "Сохранить",
        width=157 if fresh else 127,
    )


def memo(win, record, cards):
    if win.sheet:
        return
    sid = record.session_id
    dlg = Dialog(win, "Заметка о проверке")
    field = W.QPlainTextEdit()
    field.setTabChangesFocus(True)
    field.setObjectName("memo")
    field.setAccessibleName("Наблюдения, до 800 знаков")
    field.setPlainText(record.memo)
    field.setFixedHeight(129)
    field.setPlaceholderText("Например, вибрация на холостом ходу")
    t = win.theme
    field.setStyleSheet(
        f"QPlainTextEdit{{background:{t.field};border:1px solid {t.stroke};border-radius:11px;padding:10px;}}QPlainTextEdit:focus{{border:1px solid {t.amber};}}"
    )
    counter = paragraph("")
    counter.setObjectName("memoCount")
    body = column(
        paragraph(record.name + " · " + record.display_date, height=21),
        column(Ink("Наблюдения", 13, 20, bold=True), field, counter, gap=7),
        gap=17,
    )
    if record.binding not in ("private", "vin"):
        body.addWidget(
            dlg.action(
                "assign",
                "Изменить привязку",
                "link",
                lambda: assign(win, record, cards),
                mode="link",
                full=False,
            )
        )
    writer = win.lab.memo if win.in_demo else history.save_memo

    def save():
        text = history.clean(field.toPlainText(), 800, multiline=True)
        return lambda: writer(sid, text)

    submit(
        dlg,
        body,
        save,
        sid=sid,
        height=(432 if record.binding in ("private", "vin") else 493),
    )

    def count():
        used = len(field.toPlainText().strip())
        counter.setText(
            f"{used} из 800" + (f" · Сократите на {used - 800}" if used > 800 else "")
        )
        dlg.actions["save"].setEnabled(used <= 800)

    field.textChanged.connect(count)
    count()


def block_summary(block):
    codes = list(dict.fromkeys(i.code for i in block.issues))
    partial = any(block.get(q).status not in ("ok", "empty") for q in CODES)
    if codes:
        return ", ".join(codes) + (" · частично" if partial else "")
    return "Неполное чтение" if partial else "Кодов нет"


def compare(win, after, records, address=None, before_id=None):
    if win.sheet:
        return
    if not after.result:
        win.show_sheet(
            "Сравнение", "В этой проверке нет сопоставимых ответов по адресам."
        )
        return
    address = address or after.result.blocks[0].address
    choices = [r for r in records if history.compatible(r, after, address)]
    choices.sort(key=lambda r: r.time, reverse=True)
    if not choices:
        win.show_sheet(
            "Сравнение",
            "Нет сопоставимых проверок. Нужна более ранняя запись той же машины с тем же источником, протоколом и адресом ответа.",
        )
        return
    before = next((r for r in choices if r.session_id == before_id), choices[0])
    win.pairs[after.session_id] = (before.session_id, address)
    dlg = Dialog(win, "Сравнение проверок", wide=True)
    options = {
        r.session_id: f"{r.display_date} · {block_summary(r.result.at(address))}"
        + ("" if win.in_demo else f" · № {r.session_id}")
        for r in choices
    }
    choice = select("before", options, before.session_id, "Исходная проверка")
    choice.currentIndexChanged.connect(
        lambda: dlg.choose(
            lambda: compare(win, after, records, address, choice.currentData())
        )
    )
    body = column(gap=0)
    body.addLayout(column(Ink("До", 13, 20, bold=True), choice, gap=7))
    body.addSpacing(17)
    body.addWidget(
        frame(
            pairs(
                [
                    ("После", after.display_date),
                    ("Автомобиль", after.name),
                    ("Адрес ответа", address),
                ],
                dlg.narrow,
            )
        )
    )
    body.addSpacing(17)
    a, b = before.result.at(address), after.result.at(address)
    rows = [
        (
            "Пробег, км",
            *(
                number(r.km) if r.km is not None else "Не указан"
                for r in (before, after)
            ),
        )
    ]
    for q, name in CODES.items():
        rows.append((name.split()[0], a.get(q).text, b.get(q).text))
    for i, q in enumerate(PARAMETERS):
        if q in a.fields or q in b.fields:
            rows.append((METRICS[i][0], a.get(q).text, b.get(q).text))
    body.addLayout(
        table(
            win.theme,
            ("Параметр", "До", "После"),
            rows,
            (39, 30, 31),
            narrow=dlg.narrow,
            compare=True,
        )
    )
    body.addSpacing(17)
    body.addWidget(Ink("Что изменилось", 15, 24, bold=True))
    from .review import saved, pair_context
    from garage import review

    try:
        c = pair_context(win, before, saved(win, after))
        result = review.analyse(after, c, before)
        lines = [result.reason] if result.reason else []
        lines.extend(
            line
            for line in result.changes
            if line.startswith(address + "/")
            and line.partition(" · ")[2] != result.reason
        )
        if result.reason in (
            review.NEED_CONDITIONS,
            review.DIFFERENT_CONDITIONS,
            review.G32,
        ) and review.eligible(before, after):
            from .review import show_review

            body.addWidget(
                dlg.action(
                    "pairConditions",
                    "Уточнить условия",
                    "edit",
                    lambda: show_review(
                        win, after.session_id, previous=before.session_id
                    ),
                )
            )
    except UsbError as exc:
        lines = [str(exc)]
    for line in lines:
        body.addWidget(paragraph(line, 14, height=29))
    body.addSpacing(17)
    body.addWidget(
        notice(
            win.theme,
            "Сравнение не заменяет сверку с прибором. Отсутствие повторного кода не доказывает устранение причины. Учитывайте режим работы двигателя.",
            "sub",
            "info",
            72,
        )
    )

    def open_prior():
        if win.in_demo:
            win.open_demo_record(before.session_id)
        else:
            win.navigate("history")
            win.active.refresh(before.session_id)

    report = dlg.action(
        "report",
        "Отчёт по этой паре",
        "file",
        lambda: win.extra("reports", sid=after.session_id),
        full=False,
    )
    dlg.footer(
        body,
        "openBefore",
        "Открыть прежнюю",
        "clock",
        open_prior,
        180,
        extra=report,
        cancel="Закрыть",
    )
    dlg.present(body, 1120)
    body.setContentsMargins(dlg.pad, dlg.pad, dlg.pad - 10, dlg.pad)


def actions_for_owner(win, number, action, address=None):
    """Фиксируем номер до чтения журнала. Устаревший ответ не меняет другой экран."""
    page = win.active

    def loaded(result, error):
        if win.active is not page or win.sheet:
            return
        if getattr(page, "detail", False) and (
            page.selected is None or page.selected["id"] != number
        ):
            return
        if error:
            win.notify(error)
            return
        cards, records = result
        record = next((r for r in records if r.session_id == number), None)
        if not record:
            win.notify("Этой проверки больше нет в журнале.")
            return
        if action == "compare":
            compare(win, record, records, address)
        elif action == "memo":
            memo(win, record, cards)
        elif action == "assign":
            assign(win, record, cards)
        elif action == "edit" and record.vehicle_id in cards:
            edit_card(win, cards[record.vehicle_id])

    background(page, history.catalog, loaded)
