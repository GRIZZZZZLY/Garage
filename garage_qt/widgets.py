"""Общие размеры и отрисовка элементов оболочки в логических пикселях."""

from dataclasses import dataclass
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from .design import font, glyph, TOKENS

L = TOKENS["layout"]


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    dense: bool = False

    @property
    def compact(self):
        return self.dense or (
            self.width > L["mobileMax"] and self.height <= L["compactMaxHeight"]
        )

    phone = property(lambda s: s.width <= L["phoneMax"])
    mobile = property(lambda s: s.width <= L["mobileMax"])
    narrow = property(lambda s: s.width <= L["railNarrowMax"])
    wide = property(lambda s: s.width >= L["railWideMin"])
    stacked = property(lambda s: s.width <= L["twoMetricsMax"])
    pad = property(
        lambda s: 13 if s.dense else 16 if s.phone else 17 if s.narrow else 21
    )
    gap = property(lambda s: 10 if s.dense else 14 if s.phone else 17)

    @property
    def rail(self):
        if self.mobile:
            return 0
        return (
            L["railWide"]
            if self.wide
            else L["railNarrow"]
            if self.narrow
            else L["railNormal"]
        )

    @property
    def gutter(self):
        if self.phone:
            return 11 if self.width <= 380 else 15
        low, scale, high = L["mainHorizontalClamp"]
        return round(
            max(0, self.width - self.rail - L["contentMax"]) / 2
            + min(high, max(low, self.width * scale))
        )

    @property
    def inner(self):
        return self.width - self.rail - self.gutter * 2

    @property
    def title_size(self):
        if self.phone:
            return 25 if self.width <= 380 else 29
        return (
            30
            if self.mobile
            else 26
            if self.stacked
            else max(28, min(42, self.width * 0.0255))
        )


def tint(color, opacity):
    c = G.QColor(color)
    c.setAlphaF(opacity)
    return c


def box(p, rect, radius, fill, border=None):
    p.setBrush(
        G.QBrush(fill if isinstance(fill, (G.QColor, G.QGradient)) else G.QColor(fill))
    )
    p.setPen(G.QPen(G.QColor(border), 1) if border else C.Qt.NoPen)
    r = C.QRectF(rect)
    if border:
        r.adjust(0.5, 0.5, -0.5, -0.5)
    p.drawRoundedRect(r, radius, radius)


def mark(p, key, color, x, cy, size):
    pix = glyph(key, color, size, p.device().devicePixelRatioF())
    p.drawPixmap(C.QRectF(x, cy - size / 2, size, size), pix, C.QRectF(pix.rect()))


def measure(value, size, bold=False, spacing=0):
    return G.QFontMetricsF(font(size, bold, spacing)).horizontalAdvance(value)


def text(
    p, x, cy, value, color, size=14, bold=False, spacing=0, align="left", limit=None
):
    f = font(size, bold, spacing)
    fm = G.QFontMetricsF(f)
    if limit is not None:
        value = fm.elidedText(value, C.Qt.ElideRight, max(0, int(limit)))
    width = fm.horizontalAdvance(value)
    x -= width if align == "right" else width / 2 if align == "center" else 0
    p.setFont(f)
    p.setPen(G.QColor(color))
    p.drawText(C.QPointF(x, cy - 0.5 + (fm.ascent() - fm.descent()) / 2), value)
    return width


def lines(value, width, size, bold=False):
    result = []
    for word in value.split(" "):
        if not result or measure(result[-1] + " " + word, size, bold) > width:
            result.append(word)
        else:
            result[-1] += " " + word
    return result


def widget(layout, name=""):
    w = W.QWidget()
    w.setObjectName(name)
    w.setLayout(layout)
    return w


class Ink(W.QWidget):
    """Текстовый блок с явной высотой строки и доступным названием."""

    def __init__(
        self, value, size, height, color="text", bold=False, spacing=0, align="left"
    ):
        super().__init__()
        self.setAccessibleName(value)
        self.value, self.size_px, self.color = value, size, color
        self.bold, self.spacing, self.align = bold, spacing, align
        self.setFixedHeight(height)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            color = getattr(self.window().theme, self.color, self.color)
            x = (
                self.width()
                if self.align == "right"
                else self.width() / 2
                if self.align == "center"
                else 0
            )
            text(
                p,
                x,
                self.height() / 2,
                self.value,
                color,
                self.size_px,
                self.bold,
                self.spacing,
                self.align,
                self.width() + 1,
            )


class Action(W.QAbstractButton):
    """Настоящая кнопка Qt с общей обработкой клавиатуры и видимым фокусом."""

    def __init__(self, name, title, action, height=42, width=None):
        super().__init__()
        self.setObjectName(name)
        self.setText(title)
        self.setAccessibleName(title)
        self.setFocusPolicy(C.Qt.StrongFocus)
        self.setCursor(C.Qt.PointingHandCursor)
        self.setAttribute(C.Qt.WA_Hover)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)
        self.setFixedHeight(height)
        if width is not None:
            self.setFixedWidth(width)
        self.clicked.connect(lambda: action())

    def keyPressEvent(self, event):
        if event.key() in (C.Qt.Key_Return, C.Qt.Key_Enter):
            if not event.isAutoRepeat():
                self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            p.setRenderHint(G.QPainter.Antialiasing)
            theme = self.window().theme
            if not self.isEnabled():
                p.setOpacity(0.42)
            self.draw(p, theme, self.width(), self.height())
            if self.isDown():
                box(p, self.rect(), 10, tint(theme.text, 0.1))
            if self.hasFocus() and self.window().keyboard_focus:
                p.setBrush(C.Qt.NoBrush)
                p.setPen(G.QPen(G.QColor(theme.sky), 2))
                p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 9, 9)


class Button(Action):
    def __init__(
        self,
        name,
        title,
        symbol,
        action,
        *,
        mode="plain",
        size=13,
        height=42,
        pad=15,
        width=None,
    ):
        self.mode, self.symbol, self.size_px = mode, symbol, size
        link = mode == "link"
        extra = (22 if link else 25) if symbol else 0
        if width is None:
            width = round(
                measure(title, size, True) + extra + (0 if link else 2 * pad + 2)
            )
        super().__init__(name, title, action, height, width)
        self.natural = width

    def draw(self, p, t, w, h):
        hover = self.underMouse()
        hero = TOKENS["hero"]
        color = t.text
        if self.mode == "link":
            color = t.amber if not hover else t.text
        elif self.mode == "ghost":
            color = (
                hero["muted"] if self.symbol == "edit" else t.text if hover else t.sub
            )
        elif self.mode == "prime":
            box(
                p,
                self.rect(),
                10,
                t.btn if isinstance(self.window(), W.QDialog) else hero["btn"],
            )
            color = t.contrast
        else:
            dark = self.mode == "dark"
            color = hero["text"] if dark else t.hot if self.mode == "danger" else t.text
            box(
                p,
                self.rect(),
                10,
                hero["soft"] if dark else t.soft,
                t.faint if hover else hero["stroke"] if dark else t.stroke,
            )
        if hover and self.mode != "link":
            box(
                p,
                self.rect(),
                10,
                tint("#ffffff" if self.mode in ("prime", "dark") else t.text, 0.09),
            )
        size = self.size_px
        link = self.mode == "link"
        extra = (22 if link else 25) if self.symbol else 0
        while size > 10 and measure(self.text(), size, True) + extra > w + 1:
            size -= 1
        left = (w - measure(self.text(), size, True) - extra) / 2
        if self.symbol and not link:
            if self.text():
                mark(p, self.symbol, color, left, h / 2, 17)
            else:
                mark(p, self.symbol, color, (w - 20) / 2, h / 2, 20)
        text(p, left + (0 if link else extra), h / 2, self.text(), color, size, True)
        if link and self.symbol:
            mark(p, self.symbol, color, w - left - 16, h / 2, 16)
