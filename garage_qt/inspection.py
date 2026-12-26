"""Журнал USB, карточки машин и сверка. Этот экран работает только с файлами."""

import json
from pathlib import Path
from PySide6 import QtWidgets as W
from .vehicle import VehicleIcon

from garage import PROFILES
from garage.engine_log import session_rows, all_sessions, session_name
from garage.history import record_text, binding_history
from .history_view import History
from .history_forms import actions_for_owner
from garage.inspection import (
    FIELDS,
    vehicle,
    save_vehicle,
    progress,
    review_text,
    eligible,
    saved_review,
    save_review,
)
from garage.inspection_text import SAMPLES, STEPS, session_title
from garage.library import ROOT
from garage.obd import CODES, LIVE, UNITS
from garage.pids import KEY_PIDS
from garage.usb import UsbError
from garage.usb_report import read_record, export_session
from .study import Study
from .design import (
    CheckBox,
    btn,
    card,
    column,
    combo,
    confirm,
    icon,
    label,
    responsive,
    row,
    text_area,
)
from .preflight import summary


class Inspections(W.QWidget):
    def __init__(self, w):
        super().__init__()
        self.win = w
        self.detail = False
        self.whole = False
        self.setObjectName("base")
        self.key = w.car.profile
        self.cards = {}
        self.select = combo([], -1)
        self.select.activated.connect(self.show_session)
        self.by_address = btn(
            "Диагностика", lambda: self.win.diagnose(self.study), True
        )
        self.by_address.setObjectName("byAddress")
        self.save = btn("Сохранить отчёт", self.export)
        self._verify = btn("Сверить", self.review)
        self.result = text_area(160)
        self.heading = label("", "heading", True)
        self.start = W.QWidget()
        shortcuts = column(gap=14)
        self.start.setLayout(shortcuts)
        for symbol, title, info, action, callback in (
            (
                "plot",
                "Посмотреть поездку",
                "Учебные обороты, температура и скорость за 10 минут. Можно выбрать любую точку графика.",
                "Мониторинг",
                lambda: w.library("monitor"),
            ),
            (
                "engine",
                "Разобрать ответы блоков",
                "Изучите коды и стоп-кадр двух вымышленных блоков. Результат не влияет на статус машины.",
                "Учебный пример",
                self.example,
            ),
            (
                "inspect",
                "Подготовиться к проверке",
                "Заполните известные поля в карточке машины. Перед подключением ознакомьтесь с порядком проверки.",
                "Инструкция",
                lambda: self.display("Порядок проверки", STEPS),
            ),
        ):
            symbol_label = label("")
            symbol_label.setFixedWidth(32)
            symbol_label.setPixmap(icon(symbol, w.theme.accent).pixmap(28, 28))
            button = btn(action, callback)
            button.setFixedWidth(156)
            shortcuts.addLayout(
                responsive(
                    w,
                    symbol_label,
                    column(
                        label(title, "heading", True), label(info, "muted", True), gap=3
                    ),
                    button,
                    gap=18,
                ),
                1,
            )
        cars = responsive(w)
        for key, name in PROFILES.items():
            status = self.cards[key] = label("", "muted", True)
            selected = key == self.key
            action = btn(
                "Карточка машины" if selected else "Выбрать машину",
                self.edit_vehicle if selected else lambda k=key: self.switch_profile(k),
            )
            cars.addWidget(
                card(
                    row(
                        column(label(name, "heading"), status),
                        None,
                        VehicleIcon(key),
                    ),
                    row(action, None),
                    selected=selected,
                ),
                1,
            )
        self.legacy_cars = W.QWidget()
        self.legacy_cars.setLayout(cars)
        self.legacy = W.QWidget()
        self.actions = W.QWidget()
        line = responsive(w, gap=8, limit=715)
        for key, title in (
            ("memo", "Заметка"),
            ("assign", "Привязка"),
            ("edit", "Карточка"),
            ("compare", "Сравнить"),
        ):
            item = btn(
                title, lambda k=key: actions_for_owner(self.win, self.selected["id"], k)
            )
            item.setObjectName(key)
            line.addWidget(item)
            if key == "edit":
                self.edit_current = item
        self.trace = btn("График записи", self.show_trace)
        self.trace.hide()
        from .review import show_review

        self.analyse = btn(
            "Разобрать эту проверку", lambda: show_review(w, self.selected["id"])
        )
        self.analyse.setObjectName("analyse")
        self.open_actions = {}
        line.addWidget(self.trace)
        line.addStretch()
        tools = responsive(w)
        tools.addWidget(self.analyse)
        from .log_preview import button
        from garage.history import check_from_row

        self.log_button = button(
            w,
            lambda: (
                check_from_row(self.selected) if self.selected is not None else None
            ),
        )
        tools.addWidget(self.log_button)
        for key, title in (
            ("reports", "Отчёты"),
            ("care", "Обслуживание"),
            ("fw", "Сведения о ПО"),
        ):
            item = btn(
                title,
                lambda k=key: w.extra(
                    k,
                    sid=self.selected["id"],
                    vehicle=self.selected["vehicle_id"]
                    if "vehicle_id" in self.selected.keys()
                    else None,
                ),
            )
            self.open_actions[key] = item
            item.setObjectName("open:" + key)
            tools.addWidget(item)
        line = column(line, tools)
        self.actions.setLayout(line)
        self.legacy.setLayout(
            column(
                responsive(
                    w,
                    btn("Вся история", lambda: w.navigate("history")),
                    label("Журнал USB", "heading"),
                    None,
                    btn("USB ELM327", w.connection),
                ),
                self.legacy_cars,
                responsive(
                    w,
                    btn("Учебный пример", self.example, True),
                    btn("Открыть JSON", self.open_record),
                    btn("Проверка ПК", lambda: self.display("Проверка ПК", summary())),
                    btn(
                        "Порядок проверки",
                        lambda: self.display("Порядок проверки", STEPS),
                    ),
                    None,
                ),
                (
                    card(
                        responsive(
                            w,
                            label("Журнал USB", "muted"),
                            self.select,
                            self.by_address,
                            self._verify,
                            self.save,
                        ),
                        self.heading,
                        self.actions,
                        (self.start, 1),
                        (self.result, 1),
                    ),
                    1,
                ),
                gap=14,
            )
        )
        self.legacy.layout().setContentsMargins(17, 12, 17, 12)
        self.legacy.hide()
        self.history = History(w, self)
        self.setLayout(column(self.history, self.legacy, gap=0))
        self.rows = None
        self.study = None

    def switch_profile(self, key):
        self.win.switch(key)
        self.win.active.show_detail()

    def ensure_legacy(self):
        # Не перечитываем старую таблицу при каждом открытии или изменении
        # размеров новой истории. Её собственный список загружается в фоне.
        if self.rows is None:
            self.refresh()

    @property
    def selected(self):
        self.ensure_legacy()
        return self._selected

    @property
    def verify(self):
        self.ensure_legacy()
        return self._verify

    def show_detail(self):
        self.detail = True
        self.ensure_legacy()
        self.history.hide()
        self.legacy.show()
        from PySide6.QtCore import Qt

        self.win.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.win.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.win.scroll.verticalScrollBar().setValue(0)

    def refresh(self, number=None):
        self.rows = []
        if number is not None:
            self.whole = True
            self.show_detail()
        error = ""
        for key, info in self.cards.items():
            try:
                rows = session_rows(key)
                info.setText(progress(key, rows))
                if key == self.key:
                    self.rows = rows
            except UsbError as exc:
                info.setText("Журнал недоступен")
                if key == self.key:
                    error = str(exc)
        if self.whole:
            try:
                self.rows = all_sessions()
            except UsbError as exc:
                self.rows = []
                error = str(exc)
        self.select.clear()
        self.select.addItems(
            [session_name(r) + " · " + session_title(r) for r in self.rows]
        )
        self.select.setPlaceholderText(
            "Выберите сеанс USB" if self.rows else "Сеансов USB пока нет"
        )
        self.select.setEnabled(bool(self.rows))
        if number is not None and not any(r["id"] == number for r in self.rows):
            self.display(
                "Снимок недоступен", error or "Этой проверки больше нет в журнале."
            )
        elif self.rows:
            self.show_session(
                next((i for i, r in enumerate(self.rows) if r["id"] == number), 0)
            )
        else:
            self.display("Журнал недоступен" if error else "С чего начать", error)

    def display(self, title, text, record=None, *, study=None):
        self.legacy_cars.setVisible(not self.whole and not study)
        self._selected = record
        self.actions.setVisible(record is not None)
        self.edit_current.setVisible(
            record is not None
            and "vehicle_id" in record.keys()
            and record["vehicle_id"] is not None
        )
        self.start.setVisible(not text)
        self.result.setVisible(bool(text))
        basic = False
        self.trace.hide()
        if record is None:
            self.select.setCurrentIndex(-1)
        else:
            try:
                self.trace.setVisible(bool(json.loads(record["details"]).get("trace")))
                basic = json.loads(record["details"]).get("kind") == "basic" and bool(
                    record["protocol"]
                )
            except (ValueError, TypeError, AttributeError, RecursionError):
                pass
        self.log_button.setEnabled(record is not None)
        self.analyse.setVisible(basic or not self.trace.isHidden())
        if basic:
            try:
                study = Study.journal(record, self.rows)
            except UsbError as exc:
                text += "\n\nРазбор по адресам недоступен. " + str(exc)
        self.study = study
        if self.detail and (study or record is not None):
            self.win.selection.choose(study, record)
            self.win.shell.refresh()
        self.by_address.setEnabled(study is not None)
        self.save.setEnabled(basic)
        for key, action in self.open_actions.items():
            action.setEnabled(
                bool(
                    record is not None
                    and (
                        "vehicle_id" in record.keys()
                        and record["vehicle_id"] is not None
                        if key == "care"
                        else study and study.origin == "journal"
                    )
                )
            )
        self._verify.setEnabled(basic and record["status"] in ("ok", "partial"))
        self.heading.setText(title)
        self.result.setPlainText(text)

    def show_trace(self):
        from .monitor import trace

        trace(self.win, self.selected)

    def show_session(self, i):
        if 0 <= i < len(self.rows):
            record = self.rows[i]
            self.select.setCurrentIndex(i)
            try:
                text, _ = review_text(record, private=True)
            except UsbError as exc:
                self.display("Сверка недоступна", str(exc))
                return
            self.display(
                session_name(record) + "  ·  Журнал USB",
                record_text(record) + "\n\n" + text + self.changes(record),
                record,
            )

    def changes(self, record):
        lines = []
        for r in binding_history(record["id"]):
            lines.append(
                f"{r['changed'][:16].replace('T', ' ')} · {r['old_vehicle'] or '—'} → {r['new_vehicle'] or '—'}"
            )
        return (
            "\n\nИзменения привязки · номера карточек\n" + "\n".join(lines)
            if lines
            else ""
        )

    def load_record(self, path, title, example=False):
        self.show_detail()
        try:
            doc, text = read_record(path, profile=self.key, example=example)
        except UsbError as exc:
            self.display("Запись недоступна", str(exc))
            return
        self.display(title, text, study=Study.file(doc, title, text))

    def example(self):
        self.load_record(
            ROOT / "qa" / SAMPLES[self.key],
            "Учебный пример  ·  " + PROFILES[self.key],
            True,
        )

    def open_record(self):
        path = W.QFileDialog.getOpenFileName(
            self,
            "Откройте record.json",
            "",
            "Запись OBD-II (*.json)",
        )[0]
        if path:
            self.load_record(Path(path), "Запись из файла")

    def export(self):
        number = self.selected["id"]
        path = W.QFileDialog.getExistingDirectory(self, "Папка для отчёта и записи")
        if path:
            self.win.notify(
                export_session(self.selected["profile"], Path(path), number)
            )
            self.refresh(number)

    def edit_vehicle(self):
        fields = vehicle(self.key)
        dlg = W.QDialog(self)
        dlg.setWindowTitle(PROFILES[self.key] + " · Карточка машины")
        form = W.QFormLayout(dlg)
        form.addRow(
            label(
                "Оставьте неизвестные поля пустыми. Не вводите VIN и личные данные.",
                "muted",
            )
        )
        edits = {}
        for key, name in FIELDS.items():
            edits[key] = W.QLineEdit(fields.get(key, ""))
            form.addRow(name, edits[key])
        unsupported = CheckBox("По документации блок двигателя не поддерживает OBD-II")
        unsupported.setChecked("unsupported_on" in fields)
        form.addRow(unsupported)
        form.addRow(
            label(
                "Отсутствие ответа не подтверждает это ограничение.  "
                + fields.get("unsupported_on", ""),
                "muted",
            )
        )

        def save():
            save_vehicle(
                self.key,
                {k: v.text() for k, v in edits.items()},
                unsupported=unsupported.isChecked(),
            )
            dlg.accept()

        form.addRow(row(None, btn("Отмена", dlg.reject), btn("Сохранить", save, True)))
        if dlg.exec():
            self.refresh()
        dlg.deleteLater()

    def review(self):
        dlg = Review(self, self.selected)
        if dlg.exec():
            self.refresh(self.selected["id"])
        dlg.deleteLater()


class Review(W.QDialog):
    def __init__(self, parent, record):
        super().__init__(parent)
        self.record = record
        self.available = eligible(record)
        self.previous = saved_review(record)
        self.setWindowTitle(f"{session_name(record)} · Сверка сеанса № {record['id']}")
        self.setMinimumWidth(570)
        self.form = W.QFormLayout(self)
        self.address = combo(self.available, -1, "Укажите блок двигателя")
        self.pid = combo([], -1, "Выберите показание")
        self.instrument = W.QLineEdit()
        self.reference = W.QLineEdit()
        self.tolerance = W.QLineEdit()
        self.codes = {}
        self.checked = CheckBox("Машина и блок проверены в сопоставимых условиях")
        for title, field in (
            ("Блок двигателя", self.address),
            ("Прибор или программа", self.instrument),
            ("Показание Garage Lab", self.pid),
            ("Значение прибора", self.reference),
            ("Допуск в тех же единицах", self.tolerance),
        ):
            self.form.addRow(title, field)
        self.form.addRow(
            label("Укажите коды прибора через пробел или напишите «нет».", "muted")
        )
        for q, title in CODES.items():
            self.codes[q] = W.QLineEdit()
            self.form.addRow(q + "   " + title, self.codes[q])
        self.form.addRow(self.checked)
        self.form.addRow(
            row(
                None,
                btn("Отмена", self.reject),
                btn("Записать сверку", self.save, True),
            )
        )
        self.address.currentIndexChanged.connect(self.update_block)
        self.pid.currentIndexChanged.connect(self.reset_values)
        for edit in (
            self.instrument,
            self.reference,
            self.tolerance,
            *self.codes.values(),
        ):
            edit.textChanged.connect(lambda *_: self.checked.setChecked(False))
        self.update_block()
        if self.previous:
            proof = self.previous
            self.address.setCurrentText(proof["address"])
            self.pid.setCurrentIndex(self.pid.findData(proof["pid"]))
            self.reference.setText(proof["reference"])
            self.tolerance.setText(proof["tolerance"])
            self.instrument.setText(proof["instrument"])
            for q, v in proof["codes"].items():
                self.codes[q].setText(v)

    def reset_values(self):
        self.checked.setChecked(False)
        self.reference.clear()
        self.tolerance.setText("0")

    def update_block(self):
        values = self.available.get(self.address.currentText(), {})
        self.reset_values()
        self.pid.clear()
        for q, pid in LIVE.items():
            if q in values:
                self.pid.addItem(f"{KEY_PIDS[pid]} · {values[q]} {UNITS[pid]}", q)
        self.pid.setCurrentIndex(-1)
        for q, field in self.codes.items():
            field.clear()
            field.setEnabled(q in values)
            field.setPlaceholderText(
                "Garage Lab · " + (", ".join(values[q]) or "кодов нет")
                if q in values
                else "Нет данных"
            )

    def save(self):
        if self.previous and not confirm(
            self,
            "Сверка",
            "Заменить сверку этого сеанса? После замены сохраните отчёт заново.",
        ):
            return
        save_review(
            self.record["profile"],
            self.record["id"],
            address=self.address.currentText(),
            pid=self.pid.currentData(),
            reference=self.reference.text(),
            tolerance=self.tolerance.text(),
            codes={q: e.text() for q, e in self.codes.items() if e.isEnabled()},
            instrument=self.instrument.text(),
            confirmed=self.checked.isChecked(),
        )
        self.accept()
