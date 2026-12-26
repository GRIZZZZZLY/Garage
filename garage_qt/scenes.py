"""Маршруты обзора и учебных сеансов. Учебные представления работают без базы владельца и USB."""

from PySide6 import QtCore as C, QtWidgets as W
from .design import btn, card, column, label, row


class Sheet(W.QDialog):
    """Неблокирующее окно с затемнением и возвратом фокуса инициатору."""

    def __init__(self, win, title, body, actions):
        super().__init__(win, C.Qt.Dialog | C.Qt.FramelessWindowHint)
        self.setWindowTitle(title)
        self.setAttribute(C.Qt.WA_TranslucentBackground)
        if win.testAttribute(C.Qt.WA_DontShowOnScreen):
            self.setAttribute(C.Qt.WA_DontShowOnScreen)
        self.shade = W.QFrame(win)
        self.shade.setGeometry(win.rect())
        self.shade.setStyleSheet("background:rgba(0,0,0,128)")
        self.shade.show()
        self.shade.raise_()
        self.previous = win.focusWidget()
        self.actions = {}
        close = btn("×", self.reject)
        close.setAccessibleName("Закрыть")
        close.setAutoDefault(False)
        header = row(label(title, "heading", True), None, close)
        self.body = label(body, "", True)
        content = column(self.body, gap=10)
        for key, text, fn in actions:
            b = btn(text, lambda func=fn: self.choose(func))
            self.actions[key] = b
            b.setObjectName(key)
            b.setAutoDefault(False)
            content.addWidget(b)
        inside = W.QWidget()
        inside.setLayout(content)
        area = W.QScrollArea()
        area.setFrameShape(W.QFrame.NoFrame)
        area.setWidgetResizable(True)
        area.setWidget(inside)
        area.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        pane = card(header, area, pad=21, gap=15)
        pane.setStyleSheet(
            "QFrame#card{border-radius:20px} QScrollArea {background:transparent}"
        )
        inside.setAutoFillBackground(False)
        area.viewport().setAutoFillBackground(False)
        self.setLayout(column(pane))
        w = min(530, win.width() - 18)
        h = min(
            round(win.height() * 0.9),
            137 + max(28, self.body.heightForWidth(w - 49)) + len(actions) * 48,
        )
        self.resize(w, h)
        self.move(
            win.mapToGlobal(
                C.QPoint(
                    (win.width() - w) // 2,
                    win.height() - h if win.metrics.phone else (win.height() - h) // 2,
                )
            )
        )
        self.finished.connect(self.restore)
        if self.actions:
            next(iter(self.actions.values())).setFocus()

    def choose(self, fn):
        self.accept()
        fn()

    def restore(self, _):
        self.shade.hide()
        self.shade.deleteLater()
        self.parent().sheet = None
        if self.previous is not None and self.previous.isVisible():
            self.previous.setFocus()
        self.deleteLater()


class Preview(W.QWidget):
    def __init__(self, win):
        super().__init__()
        layout = column(
            label(
                "Нет активной учебной проверки. Выберите сценарий или подключите виртуальный адаптер.",
                "muted",
                True,
            ),
            btn("Подключить виртуальный адаптер", win.wizard),
            btn("Выбрать сценарий", win.choose_demo),
            None,
        )
        self.setLayout(layout)
