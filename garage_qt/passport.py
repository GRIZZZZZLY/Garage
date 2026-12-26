"""Паспорт выбранной проверки. Все обращения к диску выполняются вне потока окна."""

from PySide6 import QtCore as C, QtWidgets as W
from garage import history, passport as p
from garage.pids import PROTOCOLS
from garage.usb import UsbError
from .design import column, row
from .dialogs import Dialog, paragraph, separator, notice
from .history_view import background
from .widgets import Button


def show(win, sid=None, key=None, editing=False):
    if win.sheet or win.in_demo:
        return

    def load():
        cards, records = history.catalog()
        item = next((x for x in records if x.session_id == sid), None)
        if sid is not None and not item:
            raise UsbError("Проверка не найдена.")
        car = cards.get(item.vehicle_id if item else key)
        if key is not None and (not car or car.vehicle_id != key):
            raise UsbError("Привязка изменилась. Откройте карточку заново.")
        return item, car, p.choices()

    def ready(data, error):
        if win.sheet or win.in_demo:
            return
        if error:
            win.notify(error)
            return
        item, car, (rows, missing) = data
        dialog(win, item, car, rows, missing, editing and car is not None)

    background(win, load, ready)


def dialog(win, item, car, rows, missing, editing, preview_fields=None):
    dlg = Dialog(
        win, "Уточнить паспорт" if editing else "Паспорт автомобиля", wide=True
    )
    sid = item.session_id if item else None
    auto = {f["key"]: f for f in item.automatic} if item else {}
    if preview_fields is not None:
        auto = {f["key"]: f for f in preview_fields}
    owner = car.owner() if car else {}
    heading = car.name if car else "Без привязки к карточке"
    if preview_fields is not None:
        heading = "Разовая проверка · без сохранения"
    body = column(
        paragraph(heading + (f"   ·   Проверка № {sid}" if sid else ""), 16, "text"),
        gap=12,
    )
    if item and item.warning:
        body.addWidget(notice(win.theme, item.warning, "amber", "info"))
    if missing:
        body.addWidget(
            notice(
                win.theme,
                "Часть справочников недоступна. Сохранённые данные доступны. Проверьте файлы "
                + ", ".join(missing),
                "amber",
                "info",
            )
        )
    if editing:
        return editor(dlg, body, item, car, rows, auto, owner)
    if preview_fields is not None:
        if not auto:
            body.addWidget(
                paragraph(
                    "В локальных справочниках нет совпадения. Проверьте номер по документам."
                )
            )
    elif not car:
        body.addWidget(
            paragraph("Для сохранения уточнений выберите «Привязка» в диагностике.")
        )
    elif item and owner != dict(item.owner):
        body.addWidget(
            paragraph(
                "Показаны текущие уточнения владельца. В отчёте остаются сведения на момент проверки."
            )
        )

    def line(name, value, state, source=""):
        body.addWidget(separator())
        title = paragraph(name, 13, "sub")
        text = paragraph(value or "—", 15, "text")
        status = paragraph(state, 12, "sub")
        if state in (p.AUTO, p.USER, p.READ, p.ASK):
            tone = {p.AUTO: "mint", p.READ: "sky", p.USER: "sky", p.ASK: "amber"}[state]
            status.setStyleSheet(f"font-size:12px;color:{getattr(win.theme, tone)}")
        if dlg.narrow:
            body.addLayout(column(title, text, status, gap=4))
        else:
            body.addLayout(row((title, 27), (text, 37), (status, 36)))
        if source:
            body.addWidget(paragraph(source, 12))

    sources = sorted({f["evidence"] for f in auto.values() if f["value"]})
    if sources:
        body.addWidget(paragraph(" · ".join(sources), 12))
    for k, name in p.LABELS.items():
        field = auto.get(k, {})
        value = field.get("value")
        state = field.get("status", p.UNKNOWN)
        detail = field.get("evidence", "")
        if field.get("options"):
            detail = "Варианты · " + ", ".join(field["options"]) + "   ·   " + detail
        if owner.get(k):
            if value:
                detail = f"{p.AUTO} · {value}   ·   {detail}"
            value, state = owner[k], p.USER
        elif value:
            detail = ""
        line(name, value, state, detail)
    if item:
        protocol = PROTOCOLS.get(item.protocol)
        line("Протокол", protocol, p.READ if protocol else p.UNKNOWN)
        addresses = [b.address for b in item.result.blocks] if item.result else []
        line("Адреса ответа", ", ".join(addresses), p.READ if addresses else p.UNKNOWN)
        for addr in addresses:
            version = dict(item.versions).get(addr)
            line("ПО · " + addr, version, p.READ if version else p.UNKNOWN)
    body.addWidget(
        paragraph(
            "Модельный год может отличаться от даты выпуска. Версии ПО в обычном опросе не запрашиваются."
        )
    )
    body.addWidget(
        paragraph(
            "VIN обрабатывается на этом компьютере. vPIC охватывает прежде всего рынок США. Для России есть отдельные правила Logan и Kalina. Каталоги OBDScanner и vehicle-makes-models дают подсказки для ручного выбора.",
            12,
        )
    )
    if car:
        dlg.footer(
            body,
            "editPassport",
            "Уточнить",
            "edit",
            lambda: show(win, sid, car.vehicle_id, True),
            140,
            cancel="Закрыть",
        )
    elif preview_fields is not None:
        dlg.footer(
            body,
            "another",
            "Другой VIN",
            "car",
            lambda: preview(win),
            160,
            cancel="Закрыть",
        )
    dlg.present(body, 838)


def editor(dlg, body, item, car, rows, auto, owner):
    win = dlg.win
    body.addWidget(
        paragraph(
            "Выберите вариант или введите своё значение. Пустое поле оставляет ответ справочника без подтверждения. Паспорт не даёт разрешения на запросы к блокам."
        )
    )
    controls = {}
    for k, title in p.LABELS.items():
        field = auto.get(k, {})
        value = field.get("value")
        control = W.QLineEdit()
        controls[k] = control
        control.setObjectName("passport_" + k)
        control.setAccessibleName(title)
        control.setPlaceholderText(
            value or ("ГГГГ-ММ-ДД" if k == "produced" else "Неизвестно")
        )
        control.setText(owner.get(k, ""))
        control.setClearButtonEnabled(True)
        control.setFixedHeight(43)
        layout = column(gap=4)
        layout.addWidget(
            paragraph(
                title + (f"   ·   По справочнику {value}" if value else ""), 13, "text"
            )
        )
        if k in ("make", "model", "generation", "engine") or field.get("options"):

            def offer(target=control):
                target.setFocus()
                popup = target.completer()
                popup.setCompletionPrefix("")
                popup.complete()

            choose = Button(
                "variants_" + k, "Варианты", "", offer, mode="plain", width=102
            )
            layout.addLayout(row((control, 1), choose))
            control.variants = choose
        else:
            layout.addWidget(control)
        body.addLayout(layout)
        if field.get("options"):
            body.addWidget(
                paragraph("Уточните по документам · " + ", ".join(field["options"]), 12)
            )
        completion = W.QCompleter(control)
        completion.setCaseSensitivity(C.Qt.CaseInsensitive)
        completion.setFilterMode(C.Qt.MatchContains)
        completion.setModel(C.QStringListModel(completion))
        completion.setMaxVisibleItems(7)
        control.setCompleter(completion)

    def effective(k):
        return controls[k].text().strip() or auto.get(k, {}).get("value") or ""

    def update():
        selected = p.suggest(
            rows, effective("make"), effective("model"), effective("model_year")
        )
        for k, control in controls.items():
            f = auto.get(k, {})
            names = list(f.get("options", []))
            if f.get("value"):
                names.insert(0, f["value"])
            names.extend(sorted(selected.get(k, ()), key=str.casefold))
            control.completer().model().setStringList(list(dict.fromkeys(names)))
            if hasattr(control, "variants"):
                control.variants.setEnabled(bool(names))

    update()
    for k in ("make", "model", "model_year"):
        controls[k].editingFinished.connect(update)

    def confirm():
        for k, field in auto.items():
            if field.get("value") and not controls[k].text().strip():
                controls[k].setText(field["value"])
        update()

    if any(f.get("value") for f in auto.values()):
        body.insertWidget(
            2, Button("confirmPassport", "Подставить из справочника", "check", confirm)
        )
    error = paragraph("", 13, "hot")
    error.hide()
    body.addWidget(error)
    sid = item.session_id if item else None

    def done(_, message):
        if win.sheet is not dlg:
            return
        dlg.setEnabled(True)
        if message:
            error.setText(message)
            error.show()
            dlg.area.ensureWidgetVisible(error)
            return
        dlg.accept()
        if win.active.objectName() == "history" or hasattr(win.active, "records"):
            win.navigate("history")
        show(win, sid, car.vehicle_id)

    def save():
        data = {k: c.text().strip() for k, c in controls.items()}
        dlg.setEnabled(False)

        def apply():
            return history.save_card(car.vehicle_id, name=car.name, km=car.km, **data)

        background(dlg, apply, done)

    dlg.footer(body, "savePassport", "Сохранить", "check", save, 147, validate=True)
    dlg.present(body, 840)


def preview(win):
    """Разовая проверка без сохранения, создания ключа и доступа к журналу."""
    import re

    if win.sheet or win.in_demo or win.private:
        return
    dlg = Dialog(win, "Проверить VIN")
    value = W.QLineEdit()
    value.setObjectName("vinInput")
    value.setAccessibleName("VIN")
    value.setPlaceholderText("17 латинских букв и цифр")
    value.setEchoMode(W.QLineEdit.PasswordEchoOnEdit)
    value.setFixedHeight(43)
    dlg.finished.connect(lambda _: value.clear())
    error = paragraph("", 13, "hot")
    error.hide()
    body = column(
        paragraph(
            "Введите VIN из документов. Поиск идёт на этом компьютере. Номер и результаты не сохраняются. Проверка не привязывает машину к истории."
        ),
        value,
        error,
        gap=16,
    )

    def complete(data, message):
        if win.sheet is not dlg:
            return
        dlg.accept()
        if not win.in_demo and not win.private:
            fields, missing = data
            dialog(win, None, None, (), missing, False, fields)

    def search():
        vin = value.text().strip()
        if (
            not vin.isascii()
            or not re.fullmatch("[A-HJ-NPR-Z0-9]{17}", vin.upper())
            or len(set(vin.upper())) == 1
        ):
            error.setText(
                "Проверьте длину и символы VIN. Буквы I, O и Q не используются."
            )
            error.show()
            value.setFocus()
            return
        value.clear()
        dlg.setEnabled(False)
        background(
            dlg,
            lambda: (p.identify(vin.upper().encode("ascii")), p.choices()[1]),
            complete,
        )

    value.returnPressed.connect(search)
    dlg.footer(body, "decodeVIN", "Проверить", "check", search, 152, validate=True)
    dlg.present(body, 350)
    value.setFocus()
