"""Общие элементы мастера, справки и настроек."""

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from shiboken6 import isValid

from .design import column, row, combo, glyph, label
from .widgets import Button, Ink, box, widget, tint, measure


def select(key, options, value, title):
    field = combo(options.values(), list(options).index(value))
    for i, data in enumerate(options):
        field.setItemData(i, data)
    field.setObjectName(key)
    field.setToolTip(field.currentText())
    field.currentTextChanged.connect(field.setToolTip)
    field.setAccessibleName(title)
    field.setFixedHeight(43)
    return field


def paragraph(value, size=13, tone="sub", height=0):
    p = label(value, "", True)
    p.setProperty("tone", tone)
    p.setStyleSheet(f"font-size:{size}px")
    if height:
        p.setMinimumHeight(height)
    return p


def separator():
    rule = W.QFrame()
    rule.setObjectName("rule")
    rule.setFixedHeight(1)
    return rule


def symbol(key, color, size=18):
    icon = W.QLabel()
    icon.setFixedSize(size, size)
    icon.setPixmap(glyph(key, color, size, icon.devicePixelRatioF()))
    return icon


def frame(body, name="inset", pad=16):
    item = W.QFrame()
    item.setObjectName(name)
    body.setContentsMargins(pad, pad, pad, pad)
    item.setLayout(body)
    return item


def notice(theme, message, tone="sub", ic="shield", height=0):
    color = getattr(theme, tone)
    icon = symbol(ic, color)
    line = row(icon, (paragraph(message, 13, "text"), 1), gap=11)
    line.setAlignment(icon, C.Qt.AlignTop)
    result = frame(line, "note", 14)
    result.setMinimumHeight(height)
    result.setStyleSheet(
        f"QFrame#note{{border-radius:11px; background:{tint(color, 0.06).name(G.QColor.HexArgb)}; border:1px solid {tint(color, 0.28).name(G.QColor.HexArgb)};}}"
    )
    return result


def fields_style(t):
    return f"""
    QFrame#inset,QComboBox,QLineEdit,QSpinBox {{background:{t.field};border:1px solid {t.stroke};border-radius:10px;}}
    QComboBox:focus,QLineEdit:focus,QSpinBox:focus {{border:1px solid {t.amber};}}
    QComboBox,QLineEdit,QSpinBox {{padding:0 16px; min-height:41px; max-height:41px;}}
    QLabel[tone="sub"] {{color:{t.sub};}}
    QLabel[tone="hot"] {{color:{t.hot};}}
    QCheckBox {{font-size:13px;spacing:10px;}}
    QCheckBox:focus {{color:{t.amber};}}
    """


def expand(button):
    button.setMinimumWidth(0)
    button.setMaximumWidth(16777215)
    return button


def pairs(items, narrow=False):
    stack = column(gap=0)
    for i, (name, value) in enumerate(items):
        if i:
            stack.addWidget(separator())
        if narrow or measure(name, 13) + measure(value, 13, True) > 428:
            stack.addWidget(Ink(name, 13, 21, "sub"))
            stack.addWidget(paragraph(value, 13, "text", 25))
        else:
            stack.addLayout(
                row(
                    (Ink(name, 13, 42, "sub"), 1),
                    (Ink(value, 13, 42, "text", True, align="right"), 2),
                    gap=0,
                )
            )
    return stack


class Dialog(W.QDialog):
    """Настоящее модальное окно. Заголовок остаётся видимым при прокрутке."""

    def __init__(self, win, title, *, wide=False):
        super().__init__(win, C.Qt.Dialog | C.Qt.FramelessWindowHint)
        self.win = win
        self.setAttribute(C.Qt.WA_TranslucentBackground)
        if win.testAttribute(C.Qt.WA_DontShowOnScreen):
            self.setAttribute(C.Qt.WA_DontShowOnScreen)
        self.setWindowTitle(title)
        self.previous = win.focusWidget()
        self.actions = {}
        self.theme = t = win.theme
        self.keyboard_focus = True
        self.setStyleSheet(
            fields_style(t) + "QScrollArea {background:transparent; border:none;}"
        )
        self.width_px = min(725 if wide else 530, round(win.width() * 0.94))
        self.narrow = self.width_px < 480
        self.pad = 15 if self.narrow else 22
        self.inner = self.width_px - 2 * self.pad - 2
        close = Button("close", "", "x", self.reject, mode="ghost", height=38, width=38)
        close.setAccessibleName("Закрыть")
        self.actions["close"] = self.x_button = close
        size = 19
        while size > 14 and measure(title, size, True, -0.5) > self.inner - 51:
            size -= 1
        self.heading = Ink(title, size, 38, "text", True, -0.5)
        header = row(self.heading, close)
        header.setContentsMargins(self.pad, 18, self.pad - 1, 14)
        self.area = W.QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        self.area.setFrameShape(W.QFrame.NoFrame)
        self.area.viewport().setAutoFillBackground(False)
        layout = self.dialog_layout = column(header, separator(), (self.area, 1), gap=0)
        layout.setContentsMargins(1, 1, 1, 1)
        self.setLayout(layout)
        self.finished.connect(self.restore)
        self.shade = W.QFrame(win)
        self.shade.setGeometry(win.rect())
        self.shade.setStyleSheet("background:rgba(4,8,12,196)")
        self.shade.hide()

    def present(self, body, height):
        content = widget(body)
        body.setContentsMargins(self.pad, self.pad, self.pad, self.pad)
        self.area.setWidget(content)
        # После полей формы в порядке перехода по Tab.
        if hasattr(self, "footer_layout"):
            self.dialog_layout.addWidget(separator())
            self.dialog_layout.addLayout(self.footer_layout)
        content.setAutoFillBackground(False)
        self.resize(self.width_px, min(height, round(self.win.height() * 0.90)))
        self.move(
            self.win.mapToGlobal(
                C.QPoint(
                    (self.win.width() - self.width()) // 2,
                    self.win.height() - self.height()
                    if self.win.metrics.phone
                    else (self.win.height() - self.height()) // 2,
                )
            )
        )
        self.win.sheet = self
        effect = W.QGraphicsBlurEffect()
        effect.setBlurRadius(7)
        self.win.centralWidget().setGraphicsEffect(effect)
        self.shade.show()
        self.shade.raise_()
        self.open()
        self.x_button.setFocus(C.Qt.TabFocusReason)

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            p.setRenderHint(G.QPainter.Antialiasing)
            box(p, self.rect(), 20, self.theme.card, self.theme.stroke)

    def choose(self, fn):
        if self.win.sheet is self:
            self.accept()
            fn()

    def action(self, key, title, ic, fn, *, mode="plain", full=True, width=None):
        b = Button(key, title, ic, lambda: self.choose(fn), mode=mode, width=width)
        self.actions[key] = b
        return expand(b) if full else b

    def entry(self, key, title, sub, ic, tone, fn, *, divider=False, compact=False):
        from .overview import Entry

        pad = 12 if compact else 17
        b = Entry(
            self.win.metrics,
            self.inner - 10,
            key,
            title,
            sub,
            ic,
            tone,
            lambda: self.choose(fn),
            top=pad,
            bottom=pad + int(compact),
            divider=divider,
        )
        self.actions[key] = b
        return b

    def footer(
        self,
        body,
        key,
        title,
        ic,
        fn,
        width,
        back=None,
        cancel="Отмена",
        *,
        validate=False,
        extra=None,
    ):
        body.addStretch()
        body = column(gap=8)
        body.setContentsMargins(self.pad, 10, self.pad, 12)
        self.footer_layout = body
        if validate:
            primary = self.actions[key] = Button(
                key, title, ic, fn, mode="prime", width=width
            )
        else:
            primary = self.action(
                key, title, ic, fn, mode="prime", full=False, width=width
            )
        if back:
            secondary = self.action("back", cancel, "", back, mode="ghost", full=False)
        else:
            secondary = Button("cancel", cancel, "", self.reject, mode="ghost")
            self.actions["cancel"] = secondary
        if (
            extra is not None
            and width + secondary.width() + extra.width() + 50 <= self.inner
        ):
            body.addLayout(row(extra, None, secondary, primary, gap=10))
            return
        if extra is not None:
            body.addWidget(expand(extra))
        if width + secondary.width() + 10 > self.inner - 10:
            body.addLayout(column(expand(primary), expand(secondary)))
        else:
            body.addLayout(row(None, secondary, primary, gap=10))

    def restore(self, _):
        self.shade.hide()
        self.shade.deleteLater()
        self.win.centralWidget().setGraphicsEffect(None)
        self.win.sheet = None
        if (
            self.previous is not None
            and isValid(self.previous)
            and self.previous.isVisible()
        ):
            self.previous.setFocus()
        self.deleteLater()


def open_child(parent, launch):
    """Вернуть прежнюю форму, включая её несохранённые поля и прокрутку."""
    old = parent.focusWidget()
    win = parent.win
    parent.hide()
    parent.shade.hide()
    win.sheet = None

    def restore():
        win.sheet = parent
        parent.shade.show()
        parent.shade.raise_()
        parent.show()
        parent.raise_()
        if old is not None and isValid(old):
            old.setFocus()

    try:
        launch()
    finally:
        if win.sheet:
            win.sheet.finished.connect(restore)
        else:
            restore()
