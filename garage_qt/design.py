"""Палитры, шрифты и пиктограммы настольного интерфейса Garage Lab."""

import json
from dataclasses import dataclass
from functools import lru_cache

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtSvg import QSvgRenderer
from garage.paths import ROOT

ASSETS = ROOT / "garage-plan" / "assets"
TOKENS = json.loads((ASSETS / "tokens.json").read_text(encoding="utf-8"))
ICONS = json.loads((ASSETS / "icons.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Theme:
    name: str
    bg: str
    rail: str
    card: str
    soft: str
    field: str
    stroke: str
    rule: str
    text: str
    sub: str
    faint: str
    amber: str
    mint: str
    sky: str
    hot: str
    violet: str
    btn: str
    contrast: str = "#211906"

    # Прежние страницы и графики обращаются к этим именам.
    panel = property(lambda p: p.card)
    raised = property(lambda p: p.soft)
    border = property(lambda p: p.stroke)
    muted = property(lambda p: p.sub)
    accent = property(lambda p: p.amber)
    colors = property(lambda p: (p.amber, p.mint, p.sky, p.violet))
    nav = property(lambda p: p.rail)
    warning = property(lambda p: p.hot)


THEMES = (Theme("Гараж", **TOKENS["themes"]["dark"]),)


@lru_cache(maxsize=1)
def brand_image():
    image = G.QImage(str(ROOT / "garage" / "brand.png"))
    if image.isNull():
        raise ValueError("Недоступен логотип Garage Lab")
    return image


@lru_cache(maxsize=32)
def _scaled_mark(width):
    return brand_image().scaledToWidth(width, C.Qt.SmoothTransformation)


def draw_brand(painter, x, cy, width):
    image = _scaled_mark(round(width * painter.device().devicePixelRatioF()))
    painter.drawImage(C.QRectF(x, cy - width / 4, width, width / 2), image)


@lru_cache(maxsize=1)
def register_fonts():
    for weight in (400, 700):
        path = ASSETS / "fonts" / f"Inter-{weight}.ttf"
        index = G.QFontDatabase.addApplicationFont(str(path))
        if index < 0 or "Inter" not in G.QFontDatabase.applicationFontFamilies(index):
            raise ValueError(f"Не удалось загрузить {path.name}")
        if G.QFontInfo(font(14, weight == 700)).family() != "Inter":
            raise ValueError("Шрифт Inter недоступен")


@lru_cache(maxsize=128)
def font(size, bold=False, spacing=0):
    f = G.QFont(["Inter", "Segoe UI"])
    f.setPixelSize(round(size))
    f.setBold(bold)
    f.setHintingPreference(G.QFont.PreferNoHinting)
    f.setLetterSpacing(G.QFont.AbsoluteSpacing, spacing)
    f.setFeature(G.QFont.Tag("tnum"), 1)
    return f


@lru_cache(maxsize=384)
def glyph(name, color, size, dpr):
    paths = {"plot": "pulse", "inspect": "list", "engine": "diag"}
    d = ICONS[paths.get(name, name)]
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{d["viewBox"]}">'
        f'<path d="{d["d"]}" stroke="{color}" stroke-width="{d["strokeWidth"]}" '
        f'stroke-linecap="{d["cap"]}" stroke-linejoin="{d["join"]}" fill="{d["fill"]}"/></svg>'
    )
    px = round(size * dpr)
    pix = G.QPixmap(px, px)
    pix.fill(C.Qt.transparent)
    with G.QPainter(pix) as painter:
        QSvgRenderer(svg.encode()).render(painter)
    pix.setDevicePixelRatio(dpr)
    return pix


def icon(key, color):
    return G.QIcon(glyph(key, color, 72, 1))


def style(p):
    return f"""
    QWidget {{font: 14px "Inter";color:{p.text};}}
    QMainWindow,QDialog,QMessageBox, QWidget#base,QScrollArea {{ background:{p.bg};border:0; }}
    QLabel {{background:transparent; border:none;}}
    QLabel#title {{font-size:26px;font-weight:700;}}
    QLabel#heading {{font-size:17px;font-weight:650;}}
    QLabel#metric {{font-size:26px;font-weight:700;}}
    QLabel#muted {{color:{p.muted};font-size:13px;}}
    QLabel#eyebrow {{color:{p.muted};font-size:11px;font-weight:700;letter-spacing:1px;}}
    QLabel#badge {{color:{p.accent};font-size:12px;background:{p.raised};padding:6px 11px;border-radius:6px;font-weight:600;}}
    QLabel#warn {{color:{p.warning};}}
    QFrame#card,QFrame#selected {{background:{p.panel};border:1px solid {p.border};border-radius:17px;}}
    QFrame#selected {{border-color:{p.accent};}}
    QPushButton,QComboBox,QLineEdit,QSpinBox,QDateEdit {{
        background:{p.raised};border:1px solid {p.border};border-radius:7px;padding:7px 11px;min-height:18px;}}
    QPushButton {{font-size:13px;font-weight:600;}}
    QPushButton:hover,QComboBox:hover,QPushButton:focus,QLineEdit:focus,QComboBox:focus,QDateEdit:focus,QPlainTextEdit:focus,QTextBrowser:focus {{border-color:{p.accent};}}
    QPushButton:pressed {{background:{p.border};}}
    QPushButton#primary, QPushButton:checked {{background:{p.btn};color:{p.contrast};border:1px solid {p.accent};}}
    QPushButton#primary:hover,QPushButton:checked:hover {{border-color:{p.text};}}
    QPushButton:disabled,QPushButton#primary:disabled,QComboBox:disabled {{color:{p.muted}; background:{p.bg}; border:1px solid {p.border};}}
    QMenu {{background:{p.panel};color:{p.text};border:1px solid {p.border};padding:4px;}}
    QMenu::item {{padding:7px 25px;}}
    QMenu::item:selected {{background:{p.raised};}}
    QComboBox {{padding-right:22px;}}
    QComboBox::drop-down {{width:22px;border:none;}}
    QAbstractItemView,QPlainTextEdit,QTextBrowser {{background:{p.panel};color:{p.text};border:1px solid {p.border};
        border-radius:7px;selection-background-color:{p.btn};selection-color:{p.contrast};}}
    QComboBox QAbstractItemView {{padding:5px;min-width:180px;}}
    QPlainTextEdit,QTextBrowser {{padding:10px;}}
    QTableWidget {{gridline-color:{p.border};alternate-background-color:{p.raised};}}
    QHeaderView::section {{background:{p.raised};color:{p.muted};font-size:12px;font-weight:600;padding:7px;border:0;}}
    QSlider:horizontal {{border:2px solid transparent; border-radius:6px; padding:2px; min-height:18px;}}
    QSlider:horizontal:focus {{border-color:{p.sky};}}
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
    """Контрастная отметка с областью нажатия по всей строке."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setMinimumHeight(24)

    def hitButton(self, pos):
        return self.rect().contains(pos)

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
    w.setAccessibleName(placeholder or "Выбор значения")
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


def responsive(win, *items, limit=660, gap=9):
    """Переносим ряд целиком, не пересоздавая редакторы и таймеры."""
    line = row(*items, gap=gap)
    line.setProperty("breakpoint", limit)
    reflow(line, win.metrics.inner)
    return line


def reflow(line, width):
    line.setDirection(
        W.QBoxLayout.TopToBottom
        if width < line.property("breakpoint")
        else W.QBoxLayout.LeftToRight
    )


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
    w.setAccessibleName("Результат")
    w.setMinimumHeight(height)
    return w


def table(heads, rows=(), height=195):
    w = W.QTableWidget(0, len(heads))
    w.setHorizontalHeaderLabels(heads)
    w.setAccessibleName("Таблица · " + ", ".join(heads))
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
    dlg.setWindowTitle("Garage Lab · " + title)
    dlg.resize(810, 560)
    area = text_area()
    area.setPlainText(text)
    area.setFont(G.QFont("Consolas", 10))
    layout = W.QVBoxLayout(dlg)
    arrange(
        layout, label(title, "heading"), area, row(None, btn("Закрыть", dlg.accept))
    )
    dlg.exec()
