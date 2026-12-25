"""Палитры, пиктограммы и общие элементы окон Garage."""

from dataclasses import dataclass
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtSvg import QSvgRenderer


@dataclass(frozen=True)
class Theme:
    name: str
    bg: str
    panel: str
    raised: str
    border: str
    text: str
    muted: str
    accent: str
    contrast: str
    colors: tuple
    nav: str
    warning: str


THEMES = (
    Theme(
        "Гараж",
        "#151719",
        "#202326",
        "#2b3034",
        "#383e43",
        "#f3f4f4",
        "#abb4bc",
        "#ffc353",
        "#201a0e",
        ("#ffc353", "#ff896e", "#67c8f6"),
        "#101214",
        "#ff9877",
    ),
    Theme(
        "Дневная",
        "#eef2f6",
        "#ffffff",
        "#e9eff7",
        "#d7e0ea",
        "#142641",
        "#526880",
        "#1b61d1",
        "#ffffff",
        ("#1965db", "#c5522e", "#008577"),
        "#132843",
        "#b44420",
    ),
    Theme(
        "Ночная трасса",
        "#0b1020",
        "#121c32",
        "#1e2d48",
        "#2e405b",
        "#f1f5ff",
        "#a1b4d2",
        "#5be5df",
        "#062229",
        ("#5be5df", "#ffa887", "#b296ff"),
        "#080c19",
        "#ffac91",
    ),
)
PATHS = {
    "garage": "M2 10 L12 3 22 10 V21 H2 Z M6 21 V11 H18 V21 M6 14H18 M6 17H18",
    "inspect": "M3 20V4H16V9 M7 9h5 M7 13h3 M7 17h3 M3 20h8 M13 16l3 3 6-7",
    "engine": "M2 9v8 M2 13h3 M5 9h3l2-3h6l2 3h2v3h2v6h-3l-2 2H9l-3-3H5Z M10 3h6 M13 3v3",
    "plot": "M2 20V4 M2 20H22 M5 15l4-6 4 3 7-8",
    "tool": "M20 3l-4 4 1 3 3 1 3-4c1 6-3 9-8 8l-7 7-5-5 7-7C9 5 14 1 20 3Z",
    "sliders": "M3 6h4m4 0h10 M3 12h10m4 0h4 M3 18h6m4 0h8 M7 4h4v4H7Z M13 10h4v4h-4Z M9 16h4v4H9Z",
    "chip": "M5 5h14v14H5Z M9 9h6v6H9Z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3",
    "report": "M5 2h10l4 4v16H5Z M14 2v5h5 M9 11h6m-6 4h6m-6 4h4",
    "usb": "M7 3v5m10-5v5M5 8h14v4a7 7 0 0 1-14 0Z M12 19v3",
    "speed": "M4 19a10 10 0 1 1 16 0H4 M12 15l5-7 M5 12h2 M8 7l1 2 M12 5v2",
    "temp": "M9 14V5a3 3 0 1 1 6 0v9a5 5 0 1 1-6 0Z M12 10v8 M18 6h3m-3 4h2",
    "rpm": "M2 13h5l3-9 4 16 3-10 2 3h3",
    "file": "M2 6h7l3 3h9v12H2Z M3 12h17",
    "save": "M3 3h14l4 4v14H3Z M8 3v6h8V3 M7 21v-8h10v8",
    "car": "M3 12l3-6h12l3 6v7H3Z M3 12h18 M6 16h2m8 0h2 M5 19v2m14-2v2",
    "play": "M6 4l13 8-13 8Z",
    "pause": "M8 5v14 M16 5v14",
    "clock": "M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20 M12 6v6l4 2",
}


def icon(key, color):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{PATHS[key]}" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>'
    pix = G.QPixmap(72, 72)
    pix.fill(C.Qt.transparent)
    painter = G.QPainter(pix)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return G.QIcon(pix)


def style(p):
    return f"""
    QWidget {{font: 14px "Segoe UI";color:{p.text};}}
    QMainWindow,QDialog,QMessageBox, QWidget#base,QScrollArea {{ background:{p.bg};border:0; }}
    QLabel {{background:transparent; border:none;}}
    QLabel#title {{font-size:26px;font-weight:700;}}
    QLabel#heading {{font-size:17px;font-weight:650;}}
    QLabel#metric {{font-size:26px;font-weight:700;}}
    QLabel#muted {{color:{p.muted};font-size:13px;}}
    QLabel#eyebrow {{color:{p.muted};font-size:11px;font-weight:700;letter-spacing:1px;}}
    QLabel#badge {{color:{p.accent};font-size:12px;background:{p.raised};padding:6px 11px;border-radius:6px;font-weight:600;}}
    QLabel#warn {{color:{p.warning};}}
    QFrame#card,QFrame#selected {{background:{p.panel};border:1px solid {p.border};border-radius:12px;}}
    QFrame#selected {{border-color:{p.accent};}}
    QFrame#rail {{background:{p.nav};border:0;}}
    QLabel#brand {{font-size:26px;font-weight:750;color:#ffffff;}}
    QLabel#railtext {{font-size:11px;letter-spacing:1px;font-weight:600;color:#9aa8bb;}}
    QPushButton,QComboBox,QLineEdit,QSpinBox,QDateEdit {{
        background:{p.raised};border:1px solid {p.border};border-radius:7px;padding:7px 11px;min-height:18px;}}
    QPushButton {{font-size:13px;font-weight:600;}}
    QPushButton:hover,QComboBox:hover,QPushButton:focus,QLineEdit:focus,QComboBox:focus {{border-color:{p.accent};}}
    QPushButton:pressed {{background:{p.border};}}
    QPushButton#primary, QPushButton:checked {{background:{p.accent};color:{p.contrast};border:1px solid {p.accent};}}
    QPushButton#primary:hover,QPushButton:checked:hover {{border-color:{p.text};}}
    QPushButton:disabled,QPushButton#primary:disabled,QComboBox:disabled {{color:{p.muted}; background:{p.bg}; border:1px solid {p.border};}}
    QPushButton#nav,QPushButton#profile {{text-align:left;color:#c1cbd9;background:transparent;border:0;padding:10px 12px;font-size:14px;}}
    QPushButton#profile {{font-size:13px;}}
    QPushButton#nav:hover,QPushButton#profile:hover {{background:#344150;}}
    QPushButton#nav:checked {{background:{p.accent};color:{p.contrast};}}
    QPushButton#profile:checked {{background:rgba(255,255,255,24);color:#ffffff;border:1px solid #536274;}}
    QMenu {{background:{p.panel};color:{p.text};border:1px solid {p.border};padding:4px;}}
    QMenu::item {{padding:7px 25px;}}
    QMenu::item:selected {{background:{p.raised};}}
    QComboBox {{padding-right:22px;}}
    QComboBox::drop-down {{width:22px;border:none;}}
    QAbstractItemView,QPlainTextEdit,QTextBrowser {{background:{p.panel};color:{p.text};border:1px solid {p.border};
        border-radius:7px;selection-background-color:{p.accent};selection-color:{p.contrast};}}
    QComboBox QAbstractItemView {{padding:5px;min-width:180px;}}
    QPlainTextEdit,QTextBrowser {{padding:10px;}}
    QTableWidget {{gridline-color:{p.border};alternate-background-color:{p.raised};}}
    QHeaderView::section {{background:{p.raised};color:{p.muted};font-size:12px;font-weight:600;padding:7px;border:0;}}
    QSlider::groove:horizontal {{height:5px;background:{p.border};border-radius:2px;}}
    QSlider::sub-page:horizontal {{background:{p.accent};border-radius:2px;}}
    QSlider::handle:horizontal {{background:{p.accent};width:14px;height:14px;border:2px solid {p.panel};margin:-6px 0;border-radius:8px;}}
    QScrollBar:vertical {{background:{p.bg};width:10px;margin:0;}}
    QScrollBar::handle:vertical {{background:{p.muted};min-height:22px;border-radius:4px;}}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
    QToolTip {{color:{p.text};background-color:{p.panel};padding:5px;border:1px solid {p.border};}}
    QCheckBox {{spacing:8px;}}
    QCheckBox::indicator {{width:15px;height:15px;}}
    QCheckBox::indicator {{background:{p.panel};border:1px solid {p.muted};border-radius:3px;}}
    QCheckBox::indicator:checked {{background:{p.raised};border-color:{p.accent};}}
    QCheckBox::indicator:hover {{border:1px solid {p.accent};}}
    """


def label(text, role="", wrap=False):
    item = W.QLabel(str(text))
    item.setTextFormat(C.Qt.PlainText)
    item.setObjectName(role)
    item.setWordWrap(wrap)
    return item


def btn(text, fn=None, primary=False):
    b = W.QPushButton(text)
    b.setCursor(C.Qt.PointingHandCursor)
    if primary:
        b.setObjectName("primary")
    if fn:
        b.clicked.connect(lambda checked=False: fn())
    return b


class CheckBox(W.QCheckBox):
    """Контрастная отметка на светлом и тёмном фоне."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            opts = W.QStyleOptionButton()
            self.initStyleOption(opts)
            center = (
                self.style()
                .subElementRect(W.QStyle.SE_CheckBoxIndicator, opts, self)
                .center()
            )
            painter = G.QPainter(self)
            painter.setRenderHint(G.QPainter.Antialiasing)
            painter.translate(center)
            painter.setPen(
                G.QPen(
                    self.palette().color(G.QPalette.WindowText),
                    2,
                    C.Qt.SolidLine,
                    C.Qt.RoundCap,
                    C.Qt.RoundJoin,
                )
            )
            painter.drawPolyline([C.QPointF(-4, 0), C.QPointF(-1, 3), C.QPointF(5, -3)])
            painter.end()


class Choice(W.QComboBox):
    def wheelEvent(self, event):
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.Antialiasing)
        painter.setPen(G.QPen(self.palette().color(G.QPalette.Text), 1.6))
        x, y = self.width() - 15, self.height() // 2
        painter.drawPolyline(
            [C.QPointF(x - 4, y - 2), C.QPointF(x, y + 2), C.QPointF(x + 4, y - 2)]
        )
        painter.end()


def combo(items, index=0, placeholder=""):
    w = Choice()
    w.setPlaceholderText(placeholder)
    w.addItems([str(i) for i in items])
    w.setCurrentIndex(index)
    w.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    w.setMinimumContentsLength(4)
    w.setMinimumWidth(84)
    return w


def arrange(layout, *items):
    for item in items:
        if item is None:
            layout.addStretch()
        elif isinstance(item, W.QLayout):
            layout.addLayout(item)
        elif isinstance(item, tuple):
            layout.addWidget(*item)
        else:
            layout.addWidget(item)
    return layout


def row(*items, gap=9):
    line = W.QHBoxLayout()
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(gap)
    return arrange(line, *items)


def column(*items, gap=8):
    line = W.QVBoxLayout()
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(gap)
    return arrange(line, *items)


def card(*items, pad=16, gap=10, selected=False):
    frame = W.QFrame()
    frame.setObjectName("selected" if selected else "card")
    lay = column(*items, gap=gap)
    lay.setContentsMargins(pad, pad, pad, pad)
    frame.setLayout(lay)
    return frame


def text_area(height=210):
    w = W.QPlainTextEdit()
    w.setReadOnly(True)
    w.setMinimumHeight(height)
    return w


def table(heads, rows=(), height=195):
    w = W.QTableWidget(0, len(heads))
    w.setHorizontalHeaderLabels(heads)
    w.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
    w.horizontalHeader().setDefaultAlignment(C.Qt.AlignLeft | C.Qt.AlignVCenter)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(32)
    w.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
    w.setSelectionBehavior(W.QAbstractItemView.SelectRows)
    w.setSelectionMode(W.QAbstractItemView.SingleSelection)
    w.setShowGrid(False)
    w.setAlternatingRowColors(True)
    w.setMinimumHeight(height)
    entries(w, rows)
    return w


def entries(w, rows):
    w.setRowCount(len(rows))
    for i, items in enumerate(rows):
        for j, value in enumerate(items):
            it = W.QTableWidgetItem(str(value))
            it.setToolTip(str(value))
            w.setItem(i, j, it)


def confirm(parent, title, text):
    dlg = W.QMessageBox(W.QMessageBox.Question, title, text, parent=parent)
    dlg.setTextFormat(C.Qt.PlainText)
    yes = dlg.addButton("Да", W.QMessageBox.YesRole)
    no = dlg.addButton("Нет", W.QMessageBox.NoRole)
    dlg.setDefaultButton(no)
    dlg.setEscapeButton(no)
    dlg.exec()
    return dlg.clickedButton() is yes


def details(parent, title, text):
    dlg = W.QDialog(parent)
    dlg.setWindowTitle("Garage · " + title)
    dlg.resize(810, 560)
    area = text_area()
    area.setPlainText(text)
    area.setFont(G.QFont("Consolas", 10))
    layout = W.QVBoxLayout(dlg)
    arrange(
        layout, label(title, "heading"), area, row(None, btn("Закрыть", dlg.accept))
    )
    dlg.exec()
