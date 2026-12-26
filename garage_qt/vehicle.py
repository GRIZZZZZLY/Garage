"""Одноцветные контуры для обзора и карточек истории."""

from functools import lru_cache

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtSvg import QSvgRenderer

# Общая система координат 600 × 224. Нос кузова справа.
_SEDAN = """
M 87 164 L 49 158 Q 34 155 32 146 L 29 134 Q 28 128 34 125
L 36 101 Q 36 94 45 93 L 121 84
C 177 52 192 34 272 33 C 349 32 361 39 427 87
"""
_HATCH = """
M 119 164 L 97 159 Q 83 156 82 145 L 79 135 Q 78 129 84 125
L 86 103 Q 87 98 93 94 L 117 44 Q 120 38 131 37
C 171 31 204 29 272 31 C 347 32 364 40 427 87
"""
_FRONT = """
C 468 91 518 97 545 109 Q 556 114 560 129
L 568 136 L 568 149 Q 568 157 558 159 L 519 164
C 519 101 425 101 425 164 H {right} C {right} 101 {left} 101 {left} 164 Z
"""
_GLASS = """
C 340 46 354 53 402 88
Q 404 90 400 90 L 267 87 L 274 47
"""
_REAR_GLASS = """
M 256 47 L 249 86 L 157 83 Q 151 82 157 79
C 198 55 214 49 256 47 Z
"""
_HATCH_GLASS = """
M 256 46 L 249 86 L 139 81 Q 132 81 135 75 L 145 55
Q 146 52 155 51 Q 186 45 256 46 Z
"""


@lru_cache(maxsize=8)
def contour(hatch, small, dark):
    color = "#383838" if dark else "#e2e2e2"
    # На маленькой карточке сохраняем читаемый штрих и опускаем мелкие детали.
    outline, inner = (7, 5) if small else (2.65, 1.85)
    axle = 166 if hatch else 134
    front = _FRONT.format(left=axle - 47, right=axle + 47)
    rear = _HATCH if hatch else _SEDAN
    glass = _HATCH_GLASS if hatch else _REAR_GLASS
    tail = (
        "M 86 104 L 117 105 L 108 116 L 85 116"
        if hatch
        else "M 36 104 L 77 106 L 86 117 L 36 114"
    )
    detail = (
        ""
        if small
        else f"""
        <path d="{tail} M 554 117 L 511 113 Q 523 128 559 128"/>
        <path opacity=".5" d="M {axle + 50} 102 L 449 106 M {axle + 68} 154 L 406 154"/>
    """
    )
    wheels = "".join(
        f'<circle cx="{x}" cy="161" r="36" stroke-width="{outline}"/>'
        f'<circle cx="{x}" cy="161" r="21" opacity=".58"/>'
        for x in (axle, 472)
    )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="{24 if hatch else 0} 0 600 224"
        fill="none" stroke="{color}" stroke-linecap="round" stroke-linejoin="round">
        <path d="{rear}{front}" stroke-width="{outline}"/>
        <g stroke-width="{inner}">
            <path opacity=".76" d="{glass} M 274 47 {_GLASS} Z"/>
            {wheels}
            <g opacity=".72">{detail}</g>
        </g>
    </svg>"""
    return QSvgRenderer(svg.encode())


def draw_vehicle(painter, rect, profile, *, small=False, dark=False):
    target = C.QRectF(
        C.QPointF(), C.QSizeF(600, 224).scaled(rect.size(), C.Qt.KeepAspectRatio)
    )
    target.moveCenter(rect.center())
    contour(profile == "kalina", small, dark).render(painter, target)


class VehicleIcon(W.QWidget):
    def __init__(self, profile):
        super().__init__()
        self.profile = profile
        self.setFixedSize(126, 54)

    def paintEvent(self, event):
        with G.QPainter(self) as painter:
            painter.setRenderHint(G.QPainter.Antialiasing)
            dark = G.QColor(self.window().theme.card).lightness() > 128
            draw_vehicle(
                painter, C.QRectF(self.rect()), self.profile, small=True, dark=dark
            )
