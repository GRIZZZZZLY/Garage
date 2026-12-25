"""Журнал USB, карточки машин и сверка. Этот экран работает только с файлами."""

import json
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtSvg import QSvgRenderer

from garage import PROFILES
from garage.engine_log import session_rows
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
from garage.usb_report import replay, export_session
from .design import (
    CheckBox,
    btn,
    card,
    column,
    combo,
    confirm,
    icon,
    label,
    row,
    text_area,
)
from .preflight import summary


def silhouette(compact, p):
    """Условные силуэты кузова. Поколение и комплектация не предполагаются."""
    roof = (
        "L49 16 Q55 10 70 10 H96 Q104 10 108 15 L122 33 L124 46 L120 50"
        if compact
        else "L52 16 Q58 10 71 10 H91 Q99 10 108 17 L127 29 L146 31 L149 45 L144 50"
    )
    rear = 101 if compact else 123
    window = (
        "M36 29 L55 16 Q60 13 68 13 H91 Q95 13 99 16 L106 29Z"
        if compact
        else "M36 29 L57 16 Q60 13 68 13 H91 Q96 13 103 18 L118 29Z"
    )
    wheels = "".join(
        f'<circle cx="{x}" cy="48" r="10" fill="{p.panel}"/><circle cx="{x}" cy="48" r="4" fill="{p.accent}"/>'
        for x in (29, rear)
    )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 156 66">
    <g fill="none" stroke="{p.border}" stroke-width="1"><path d="M1 58H154 M9 62H135 M2 22H30 M2 27H21"/></g>
    <g stroke="{p.accent}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none">
    <path d="M6 48 L9 36 Q13 32 29 30 {roof} H9 Z" fill="{p.accent}" fill-opacity="0.13"/>
    <path d="{window} M72 13V49 M14 41H21 M44 45H86 M63 34H68 M88 34H93" fill="{p.panel}"/>{wheels}</g></svg>"""
    pix = G.QPixmap(312, 132)
    pix.fill(C.Qt.transparent)
    paint = G.QPainter(pix)
    QSvgRenderer(svg.encode()).render(paint)
    paint.end()
    pix.setDevicePixelRatio(2)
    item = label("")
    item.setPixmap(pix)
    item.setScaledContents(True)
    item.setFixedSize(126, 54)
    return item


class Inspections(W.QWidget):
    def __init__(self, w):
        super().__init__()
        self.win = w
        self.key = w.car.profile
        self.cards = {}
        self.select = combo([], -1)
        self.select.activated.connect(self.show_session)
        self.save = btn("Сохранить отчёт", self.export)
        self.verify = btn("Сверить", self.review)
        self.result = text_area(160)
        self.heading = label("", "heading")
        self.start = W.QWidget()
        shortcuts = column(gap=14)
        self.start.setLayout(shortcuts)
        for symbol, title, info, action, callback in (
            (
                "plot",
                "Посмотреть поездку",
                "Учебные обороты, температура и скорость за 10 минут. Можно выбрать любую точку графика.",
                "Мониторинг",
                lambda: w.navigate(2),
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
                row(
                    symbol_label,
                    column(label(title, "heading"), label(info, "muted", True), gap=3),
                    button,
                    gap=18,
                ),
                1,
            )
        cars = row()
        for key, name in PROFILES.items():
            status = self.cards[key] = label("", "muted", True)
            selected = key == self.key
            action = btn(
                "Карточка машины" if selected else "Выбрать машину",
                self.edit_vehicle if selected else lambda k=key: w.switch(k),
            )
            cars.addWidget(
                card(
                    row(
                        column(label(name, "heading"), status),
                        None,
                        silhouette(key == "kalina", w.theme),
                    ),
                    row(action, None),
                    selected=selected,
                ),
                1,
            )
        self.setLayout(
            column(
                cars,
                row(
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
                        row(
                            label("Журнал USB", "muted"),
                            (self.select, 1),
                            self.verify,
                            self.save,
                        ),
                        self.heading,
                        (self.start, 1),
                        (self.result, 1),
                    ),
                    1,
                ),
                gap=14,
            )
        )
        self.refresh()

    def refresh(self, number=None):
        self.rows = []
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
        self.select.clear()
        self.select.addItems([session_title(r) for r in self.rows])
        self.select.setPlaceholderText(
            "Выберите сеанс USB" if self.rows else "Сеансов USB пока нет"
        )
        self.select.setEnabled(bool(self.rows))
        if self.rows:
            self.show_session(
                next((i for i, r in enumerate(self.rows) if r["id"] == number), 0)
            )
        else:
            self.display("Журнал недоступен" if error else "С чего начать", error)

    def display(self, title, text, record=None):
        self.selected = record
        self.start.setVisible(not text)
        self.result.setVisible(bool(text))
        basic = False
        if record is None:
            self.select.setCurrentIndex(-1)
        else:
            try:
                basic = json.loads(record["details"]).get("kind") == "basic" and bool(
                    record["protocol"]
                )
            except (ValueError, TypeError, AttributeError, RecursionError):
                pass
        self.save.setEnabled(basic)
        self.verify.setEnabled(basic and record["status"] in ("ok", "partial"))
        self.heading.setText(title)
        self.result.setPlainText(text)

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
                PROFILES[self.key] + "  ·  Журнал USB",
                record["summary"] + "\n\n" + text,
                record,
            )

    def example(self):
        self.display(
            "Учебный пример  ·  " + PROFILES[self.key],
            replay(ROOT / "qa" / SAMPLES[self.key], profile=self.key, example=True),
        )

    def open_record(self):
        path = W.QFileDialog.getOpenFileName(
            self,
            "Откройте record.json для " + PROFILES[self.key],
            "",
            "Запись OBD-II (*.json)",
        )[0]
        if path:
            self.display(
                "Запись из файла  ·  " + PROFILES[self.key],
                replay(Path(path), profile=self.key),
            )

    def export(self):
        number = self.selected["id"]
        path = W.QFileDialog.getExistingDirectory(self, "Папка для отчёта и записи")
        if path:
            self.win.notify(export_session(self.key, Path(path), number))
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
        self.setWindowTitle(
            f"{PROFILES[record['profile']]} · Сверка сеанса № {record['id']}"
        )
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
            ("Показание Garage", self.pid),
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
                "Garage · " + (", ".join(values[q]) or "кодов нет")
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
