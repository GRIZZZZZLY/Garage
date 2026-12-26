"""Время от начала записи, шкала величины и независимые непрерывные участки."""

import math
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
import pyqtgraph as pg

from garage.display import UNITS
from garage.report import _measurement
from garage.workshop import clock, segments

LABELS = (
    "Обороты двигателя",
    "Температура ОЖ",
    "Скорость",
    "Напряжение ЭБУ",
    "Краткосрочная коррекция",
    "Долгосрочная коррекция",
    "Нагрузка",
    "Температура воздуха на впуске",
)
UNITS_LIST = (*UNITS.values(), "В", "%", "%", "%", "°C")


def tick_text(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")


def scale(values, zero=True, *, divisions=6):
    actual = [v for v in values if v is not None]
    if zero or not actual:
        actual.append(0)
    lower, upper = min(actual), max(actual)
    if lower == upper:
        if not zero:
            lower -= 1
        upper += 1
    target = max((upper - lower) / divisions, 0.01)
    factor = 10 ** math.floor(math.log10(target))
    step = next(v * factor for v in (1, 2, 2.5, 5, 10) if v * factor >= target)
    start = math.floor(round(lower / step, 10))
    end = max(start + 1, math.ceil(round(upper / step, 10)))
    return [round(step * i, 6) for i in range(start, end + 1)]


def interpolate(part, smooth=True, step=10):
    """Монотонная кубическая интерполяция для равного шага, без новых экстремумов."""
    x = [i * step for i, _ in part]
    y = [v for _, v in part]
    if not smooth or len(y) < 3:
        return x, y
    slopes = [b - a for a, b in zip(y, y[1:])]
    tangent = [slopes[0]]
    for a, b in zip(slopes, slopes[1:]):
        tangent.append(2 * a * b / (a + b) if a * b > 0 else 0)
    tangent.append(slopes[-1])
    xs, ys = [], []
    for i, delta in enumerate(slopes):
        for j in range(16):
            t = j / 16
            xs.append(x[i] + step * t)
            ys.append(
                y[i]
                + t * t * (3 - 2 * t) * delta
                + t * (1 - t) * ((1 - t) * tangent[i] - t * tangent[i + 1])
            )
    return xs + [x[-1]], ys + [y[-1]]


class Overlay:
    """Общая временная шкала. Правая ось подписана в исходных единицах."""

    def __init__(self, primary, metric, samples):
        self.samples = samples
        self.metric_index = metric
        self.chart = primary
        self.color = primary.theme.colors[metric % 4]
        if self.color == primary.color:
            self.color = primary.theme.colors[(metric + 1) % 4]
        plot = primary.getPlotItem()
        plot.showAxis("right")
        self.axis = plot.getAxis("right")
        self.axis.setTextPen(pg.mkPen(self.color))
        self.axis.setPen(pg.mkPen(primary.theme.stroke))
        self.axis.setLabel(
            primary.axis_title(metric),
            color=self.color,
            **{"font-size": "12px"},
        )
        self.curve = pg.PlotDataItem(
            pen=pg.mkPen(self.color, width=2, style=C.Qt.DashLine),
            antialias=True,
            connect="finite",
        )
        self.marker = pg.ScatterPlotItem(
            size=9, pen=pg.mkPen(primary.theme.panel, width=2), brush=self.color
        )
        for obj in (self.curve, self.marker):
            plot.addItem(obj, ignoreBounds=True)
            obj.setZValue(2)

    def update(self, start, end, pos, zero=False):
        window = self.samples[start : end + 1]
        valid = [x for x in window if x is not None]
        if not valid:
            self.axis.setTicks([[]])
            self.curve.setData([], [])
            self.marker.setData([], [])
            return
        ticks = scale(valid, zero, divisions=4)
        a, b = ticks[0], ticks[-1]
        low, high = self.chart.ticks[0], self.chart.ticks[-1]

        def convert(v):
            return low + (v - a) * (high - low) / (b - a)

        self.axis.setTicks([[(convert(v), tick_text(v)) for v in ticks]])
        xs, ys = [], []
        for part in segments(window):
            x, y = interpolate(part, self.chart.smooth, 1)
            if xs:
                xs.append(start + x[0])
                ys.append(float("nan"))
            xs.extend(start + t for t in x)
            ys.extend(convert(v) for v in y)
        self.curve.setData(xs, ys)
        current = self.samples[pos]
        self.marker.setData(
            [] if current is None else [pos],
            [] if current is None else [convert(current)],
        )


class Chart(pg.PlotWidget):
    seek = C.Signal(int)
    zoomed = C.Signal(float)
    hovered = C.Signal(int)
    interval = C.Signal(int, int)

    def sizeHint(self):
        return C.QSize(180, 115 if getattr(self, "small", False) else 254)

    def __init__(
        self,
        theme,
        values,
        metric,
        *,
        small=False,
        smooth=True,
        gaps=None,
        step=10,
        compact=False,
    ):
        super().__init__(background=theme.panel)
        self.theme = theme
        self.step = step
        self.seek_limit = (len(values) - 1) * step
        self.samples = values
        # Обзор в прежнем десятисекундном разрешении остаётся доступен.
        self.values = values[::10] if step == 1 else values
        self.gaps = gaps or {}
        self.metric_index = metric
        self.small = small
        self.color = theme.colors[metric % 4]
        self.unit = UNITS_LIST[metric]
        self.compact = compact
        self.ticks = scale(values)
        self.begin, self.end = 0, 600
        self.selected = 0
        self.dragging = False
        self.range_start = None
        self.region = None
        self.setMinimumHeight(98 if small else 254)
        self.setMinimumWidth(100)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.setRenderHint(G.QPainter.Antialiasing, True)
        self.setRenderHint(G.QPainter.TextAntialiasing, True)
        self.setFocusPolicy(
            C.Qt.FocusPolicy.NoFocus if small else C.Qt.FocusPolicy.StrongFocus
        )
        self.setMouseTracking(True)
        self.viewport().setCursor(
            C.Qt.PointingHandCursor if small else C.Qt.CrossCursor
        )
        p = self.getPlotItem()
        p.setMenuEnabled(False)
        p.hideButtons()
        p.setMouseEnabled(x=False, y=False)
        p.disableAutoRange()
        p.layout.setContentsMargins(0, 3, 20 if small else 24, 0)
        self.vb = p.getViewBox()
        for side in ("left", "bottom"):
            axis = p.getAxis(side)
            axis.setPen(pg.mkPen(theme.border))
            axis.setTextPen(pg.mkPen(theme.muted))
            font = G.QFont("Segoe UI")
            font.setPixelSize(11 if small else 12)
            axis.setStyle(
                tickFont=font,
                tickLength=-3,
                tickTextOffset=5,
                autoExpandTextSpace=False,
            )
            axis.enableAutoSIPrefix(False)
        vertical = p.getAxis("left")
        vertical.setWidth(43 if small else 83)
        horizontal = p.getAxis("bottom")
        horizontal.setStyle(hideOverlappingLabels=26)
        horizontal.setHeight(24 if small else 48)
        if not small:
            props = {"color": theme.muted, "font-size": "12px"}
            vertical.setLabel(self.axis_title(metric), **props)
            horizontal.setLabel("Время от начала записи, мин:сек", **props)
        else:
            horizontal.setLabel(
                "Время, мин:сек", color=theme.muted, **{"font-size": "11px"}
            )
            horizontal.setHeight(36)
        tickset = [self.ticks[0], self.ticks[-1]] if small else self.ticks
        vertical.setTicks([[(v, tick_text(v)) for v in tickset]])
        pad = (self.ticks[-1] - self.ticks[0]) * (0.12 if small else 0.05)
        p.setYRange(self.ticks[0] - pad, self.ticks[-1] + pad, padding=0)
        # У PyQtGraph при включённой сетке X обрезаются крайние подписи времени.
        p.showGrid(x=False, y=True, alpha=0.33 if small else 0.58)
        self.parts = []
        self.draw_series(smooth)
        self.time_line = pg.InfiniteLine(
            angle=90,
            movable=False,
            pen=pg.mkPen(theme.muted, width=1, style=C.Qt.DashLine),
        )
        self.marker = pg.ScatterPlotItem(
            size=9 if small else 12,
            pen=pg.mkPen(theme.panel, width=2),
            brush=self.color,
        )
        self.time_line.setZValue(3)
        self.marker.setZValue(4)
        self.hint = pg.TextItem(
            color=theme.text,
            fill=pg.mkBrush(theme.raised),
            border=pg.mkPen(theme.border),
        )
        self.hint.setZValue(6)
        self.point_label = None
        if self.step == 1:
            self.point_label = pg.TextItem(
                color=theme.text,
                fill=pg.mkBrush(theme.raised),
                border=pg.mkPen(theme.border),
            )
            self.point_label.setZValue(5)
            p.addItem(self.point_label, ignoreBounds=True)
        self.hair = pg.InfiniteLine(angle=90, pen=pg.mkPen(self.color, width=1))
        self.hair.setZValue(5)
        for obj in (self.time_line, self.marker, self.hair, self.hint):
            p.addItem(obj, ignoreBounds=True)
        self.hair.hide()
        self.hint.hide()
        self.empty = None
        if all(v is None for v in values):
            self.empty = pg.TextItem(
                "Нет показаний", color=theme.muted, anchor=(0.5, 0.5)
            )
            p.addItem(self.empty)
        self.set_span(0, 600)

    def axis_title(self, metric):
        if self.compact:
            return UNITS_LIST[metric]
        name = {4: "Кратк. коррекция", 5: "Длит. коррекция", 7: "Воздух на впуске"}.get(
            metric, LABELS[metric]
        )
        return f"{name}, {UNITS_LIST[metric]}"

    def draw_series(self, smooth):
        self.smooth = smooth
        p = self.getPlotItem()
        for item in self.parts:
            p.removeItem(item)
        self.parts.clear()
        for part in segments(self.samples):
            x, y = interpolate(part, smooth, self.step)
            shade = G.QLinearGradient(0, self.ticks[0], 0, self.ticks[-1])
            for fraction, alpha in ((0, 3), (1, 65)):
                color = G.QColor(self.color)
                color.setAlpha(alpha)
                shade.setColorAt(fraction, color)
            if len(x) > 1:
                curve = p.plot(
                    x,
                    y,
                    pen=pg.mkPen(self.color, width=1.9 if self.small else 2.5),
                    fillLevel=self.ticks[0],
                    fillBrush=G.QBrush(shade),
                    antialias=True,
                )
                self.parts.append(curve)
            if not self.small or len(x) == 1:
                # На секундном графике отмечаем границы каждого разрыва и ряда.
                points = (
                    (part[0], part[-1]) if self.step == 1 and len(part) > 1 else part
                )
                dots = pg.ScatterPlotItem(
                    [i * self.step for i, _ in points],
                    [v for _, v in points],
                    size=5,
                    pen=pg.mkPen(self.theme.panel, width=0.7),
                    brush=self.color,
                )
                p.addItem(dots)
                self.parts.append(dots)

    def recolor(self, theme):
        """Меняем кисти без сброса времени, масштаба и таймера."""
        self.theme = theme
        self.color = theme.colors[self.metric_index % 4]
        self.setBackground(theme.panel)
        for side in ("left", "bottom"):
            axis = self.getAxis(side)
            axis.setPen(pg.mkPen(theme.border))
            axis.setTextPen(pg.mkPen(theme.muted))
            if axis.labelText:
                axis.setLabel(
                    axis.labelText, color=theme.muted, **{"font-size": "12px"}
                )
        self.time_line.setPen(pg.mkPen(theme.muted, width=1, style=C.Qt.DashLine))
        self.hair.setPen(pg.mkPen(self.color, width=1))
        self.marker.setBrush(self.color)
        self.marker.setPen(pg.mkPen(theme.panel, width=2))
        self.hint.setColor(theme.text)
        self.hint.fill = pg.mkBrush(theme.raised)
        self.hint.border = pg.mkPen(theme.border)
        if self.empty is not None:
            self.empty.setColor(theme.muted)
        self.draw_series(self.smooth)

    def set_span(self, start, end):
        span = max(30, min(600, end - start))
        self.begin = max(0, min(600 - span, start))
        self.end = self.begin + span
        if self.empty is not None:
            self.empty.setPos(self.begin + span / 2, 0.5)
        self.getPlotItem().setXRange(self.begin, self.end, padding=0.008)
        self.time_labels()
        self.zoomed.emit(span)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if hasattr(self, "time_line"):
            self.time_labels()

    def time_labels(self):
        axis = self.getPlotItem().getAxis("bottom")
        span = self.end - self.begin
        gap = G.QFontMetrics(axis.style["tickFont"]).horizontalAdvance("00:00") + 20
        width = self.width() - (64 if self.small else 112)
        if self.getAxis("right").isVisible():
            width -= 84
        capacity = max(1, min(2 if self.small else 8, width // gap))
        if not self.small:
            title = (
                "Время, мин:сек" if width < 240 else "Время от начала записи, мин:сек"
            )
            if axis.labelText != title:
                axis.setLabel(title, color=self.theme.muted, **{"font-size": "12px"})
        every = next(
            i for i in (10, 15, 20, 30, 60, 120, 300, 600) if span / i <= capacity
        )
        ticks = [
            (t, clock(t)) for t in range(0, 601, every) if self.begin <= t <= self.end
        ]
        axis.setTicks([ticks])

    def zoom(self, ratio, focus=None):
        old = self.end - self.begin
        focus = self.selected if focus is None else focus
        focus = max(self.begin, min(self.end, focus))
        span = min(600, max(30, round(old * ratio / 10) * 10))
        left = focus - (focus - self.begin) * span / old
        self.set_span(left, left + span)
        self.hide_hover()

    def select(self, sec):
        self.selected = sec
        if not self.begin <= sec <= self.end:
            span = self.end - self.begin
            self.set_span(sec - span / 2, sec + span / 2)
        value = self.samples[sec // self.step]
        self.time_line.setValue(sec)
        if self.point_label:
            self.point_label.setVisible(value is not None)
            if value is not None:
                dx = (sec - self.begin) / (self.end - self.begin)
                self.point_label.setAnchor(
                    (
                        max(0, min(1, (dx - 0.1) / 0.8)),
                        1.45
                        if value
                        < self.ticks[0] + 0.7 * (self.ticks[-1] - self.ticks[0])
                        else -0.45,
                    )
                )
                self.point_label.setText(f"  {_measurement(value)} {self.unit}  ")
                self.point_label.setPos(sec, value)
        self.marker.setData(
            [] if value is None else [sec], [] if value is None else [value]
        )

        if not self.small:
            shown = (
                f"{_measurement(value)} {self.unit}"
                if value is not None
                else "Нет данных"
            )
            self.setAccessibleDescription(
                f"{clock(sec)} · {shown}. Стрелки влево и вправо меняют время."
            )

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if self.hasFocus() and not self.small:
            with G.QPainter(self.viewport()) as painter:
                painter.setPen(G.QPen(G.QColor(self.theme.sky), 2))
                painter.drawRoundedRect(
                    self.viewport().rect().adjusted(1, 1, -1, -1), 6, 6
                )

    def keyPressEvent(self, ev):
        last = self.seek_limit
        keys = {
            C.Qt.Key.Key_Left: self.selected - self.step,
            C.Qt.Key.Key_Right: self.selected + self.step,
            C.Qt.Key.Key_Home: 0,
            C.Qt.Key.Key_End: last,
        }
        if not self.small and ev.key() in keys and not ev.modifiers():
            self.seek.emit(max(0, min(last, keys[ev.key()])))
            ev.accept()
            return
        super().keyPressEvent(ev)

    def nearest(self, pos):
        point = self.mapToScene(pos.toPoint())
        rect = self.vb.sceneBoundingRect()
        if not rect.contains(point):
            return None
        sec = self.vb.mapSceneToView(point).x()
        return (
            int(max(0, min(len(self.samples) - 1, round(sec / self.step)))) * self.step
        )

    def hide_hover(self):
        self.hint.hide()
        self.hair.hide()

    def show_region(self, limits):
        if self.region is None and limits:
            color = G.QColor(self.theme.sky)
            color.setAlpha(36)
            self.region = pg.LinearRegionItem(
                movable=False,
                brush=pg.mkBrush(color),
                pen=pg.mkPen(self.theme.sky, width=1),
            )
            self.region.setZValue(-1)
            self.getPlotItem().addItem(self.region, ignoreBounds=True)
        if self.region is not None:
            self.region.setVisible(bool(limits))
            if limits:
                self.region.setRegion(limits)

    def mouseMoveEvent(self, ev):
        sec = self.nearest(ev.position())
        if sec is None:
            self.hide_hover()
            self.hovered.emit(-1)
            return
        if self.range_start is not None:
            self.interval.emit(self.range_start, sec)
        elif self.dragging:
            self.seek.emit(sec)
        if self.step == 1:
            self.hovered.emit(sec)
        else:
            self.show_hover(sec)

    def show_hover(self, sec, extra=""):
        v = self.samples[sec // self.step]
        val = (
            self.gaps.get(sec, "Нет данных")
            if v is None
            else f"{_measurement(v)} {self.unit}"
        )
        self.hair.setValue(sec)
        fraction = (sec - self.begin) / (self.end - self.begin)
        self.hint.setAnchor((max(0, min(1, fraction)), 0))
        self.hint.setText(f"  {clock(sec)}  ·  {val}  " + extra)
        self.hint.setPos(sec, self.ticks[-1])
        self.hair.show()
        self.hint.show()

    def mousePressEvent(self, ev):
        if ev.button() == C.Qt.MouseButton.LeftButton:
            sec = self.nearest(ev.position())
            if sec is not None:
                if (
                    self.step == 1
                    and ev.modifiers() & C.Qt.KeyboardModifier.ShiftModifier
                ):
                    self.range_start = sec
                    self.interval.emit(sec, sec)
                else:
                    self.dragging = not self.small
                    self.seek.emit(sec)
            ev.accept()

    def mouseReleaseEvent(self, ev):
        if self.range_start is not None:
            sec = self.nearest(ev.position())
            if sec is not None:
                self.interval.emit(self.range_start, sec)
            self.range_start = None
        self.dragging = False
        ev.accept()

    def leaveEvent(self, ev):
        self.hide_hover()
        self.hovered.emit(-1)
        super().leaveEvent(ev)

    def wheelEvent(self, ev):
        pos = self.nearest(ev.position())
        if self.small or self.step == 1 or pos is None:
            ev.ignore()
            return
        self.zoom(0.67 if ev.angleDelta().y() > 0 else 1.5, pos)
        ev.accept()
