"""Макет дополнительного экрана. Входных данных от автомобиля здесь нет."""

from math import ceil
from secrets import randbelow
from time import monotonic
from PySide6 import QtCore as C, QtWidgets as W
from garage import review, review_demo
from .design import column, btn
from .dialogs import Dialog, paragraph, select, frame


class Preview(Dialog):
    def __init__(self, win):
        super().__init__(win, "Экран телефона · макет")
        self.timer = C.QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.tick)
        self.deadline = 0
        self.code = ""
        self.start = btn("Разрешить просмотр на 2 минуты", self.begin, True)
        self.end = btn("Отозвать доступ", self.revoke)
        self.countdown = paragraph("", 14, "text")
        self.prompt = paragraph("", 19, "text")
        self.prompt.setStyleSheet(
            f"font-size:21px;font-weight:600;color:{win.theme.amber}"
        )
        self.pin = W.QLineEdit()
        self.pin.setAccessibleName("Одноразовый код с компьютера")
        self.pin.setMaxLength(6)
        self.pin.setPlaceholderText("Шесть цифр с экрана ПК")
        self.pair = btn("Открыть учебные проверки", self.unlock)
        self.pin.returnPressed.connect(self.unlock)
        self.choose = select(
            "phoneSelect",
            {
                "trip": "08 февраля · неполная",
                "complete": "08 февраля · все ответы",
                "before": "01 февраля · код ошибки",
            },
            "trip",
            "Записи на учебном устройстве",
        )
        self.choose.currentIndexChanged.connect(self.render)
        self.title = paragraph("", 17, "text")
        self.result = paragraph("", 14)
        self.feedback = paragraph("")
        self.feedback.hide()
        self.result.setAlignment(C.Qt.AlignTop | C.Qt.AlignLeft)
        self.device = frame(
            column(
                paragraph("GARAGE LAB    /    Учебные данные", 13, "sky"),
                self.pin,
                self.pair,
                self.feedback,
                self.choose,
                self.title,
                self.result,
                gap=12,
            )
        )
        self.finished.connect(self.revoke)
        self.revoke()
        self.present(
            column(
                paragraph(
                    "Оба экрана показаны здесь, на ПК. Работают только учебные примеры. Связи с телефоном и доступа к личному журналу нет."
                ),
                self.start,
                self.countdown,
                self.prompt,
                self.end,
                self.device,
                gap=10,
            ),
            672,
        )

    def begin(self):
        self.revoke()
        self.deadline = monotonic() + 120
        self.code = f"{randbelow(1000000):06d}"
        self.tries = 3
        self.prompt.setText("Код на ПК     " + self.code)
        self.title.hide()
        self.result.hide()
        self.prompt.show()
        self.device.show()
        self.start.hide()
        self.end.show()
        self.pin.show()
        self.pair.show()
        self.tick()
        self.pin.setFocus()
        self.timer.start()

    def tick(self):
        remaining = ceil(self.deadline - monotonic())
        if remaining <= 0:
            self.revoke()
            self.countdown.setText("Время истекло. Просмотр закрыт.")
            return False
        self.countdown.setText(
            f"До отключения    {remaining // 60:02}:{remaining % 60:02}"
        )
        return True

    def unlock(self):
        if not self.code or not self.tick():
            return
        if self.pin.text() != self.code:
            self.tries -= 1
            self.pin.clear()
            if not self.tries:
                self.revoke()
                self.countdown.setText("Попытки закончились. Просмотр закрыт.")
            else:
                self.feedback.show()
                self.feedback.setText(f"Код не совпал. Осталось попыток · {self.tries}")
            return
        self.code = ""
        self.prompt.clear()
        self.feedback.clear()
        self.feedback.hide()
        self.pin.clear()
        self.prompt.hide()
        self.pin.hide()
        self.pair.hide()
        self.title.show()
        self.result.show()
        self.choose.show()
        self.choose.setCurrentIndex(0)
        self.render()

    def render(self):
        if not self.deadline or self.code or not self.tick():
            return
        item = review_demo.sample(self.choose.currentData())
        report = review.analyse(item)
        self.title.setText("Renault Logan II\n" + report.heading)
        facts = [fact for fact in report.facts if fact != report.heading]
        self.result.setText("\n\n".join(dict.fromkeys([*facts, report.step])))
        # Вложенный экран меняет высоту после ввода кода и выбора записи.
        for label in (self.title, self.result):
            width = max(120, self.inner - 56)
            label.setMinimumHeight(max(25, label.heightForWidth(width) + 6))

    def revoke(self):
        self.timer.stop()
        self.deadline = 0
        self.code = ""
        for field in (self.pin, self.title, self.result, self.feedback, self.prompt):
            field.clear()
        self.countdown.setText("Просмотр выключен.")
        self.feedback.hide()
        self.title.setMinimumHeight(0)
        self.result.setMinimumHeight(0)
        self.choose.hide()
        self.prompt.hide()
        self.device.hide()
        self.end.hide()
        self.start.show()
