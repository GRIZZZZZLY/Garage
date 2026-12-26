"""Панель отображает только срез записи, полученный от сборщика или архива."""

from time import monotonic
import pyqtgraph as pg
from PySide6 import QtCore as C, QtWidgets as W
from garage import series
from .design import column, row, btn
from .dialogs import Dialog, paragraph, select
from .connection_help import SETS

KEY = "panel/favourites"
NUMERIC = tuple(p for p in series.PIDS if p not in series.STATES)


def favourites(settings):
    parts = str(settings.value(KEY, "")).split(",")
    return tuple(dict.fromkeys(int(n) for n in parts if n in map(str, NUMERIC)))


def title(pid):
    return series.NAMES[series.PIDS.index(pid)]


def reading(pid, data, now, live=True):
    if not data:
        return "В этой записи пока нет данных"
    t, value = data[-1]
    delay = max(0, now - t)
    age = f" · задержка {delay:.1f} с" if delay >= 1 else ""
    if not live:
        last = next(((sec, v) for sec, v in reversed(data) if v is not None), None)
        if last is None:
            return "В записи только пропуски"
        sec, number = last
        note = (
            " · в конце пропуск"
            if value is None
            else " · до конца записи новых данных нет"
            if delay >= 5
            else ""
        )
        return f"{number:.5g} {series.UNITS[series.PIDS.index(pid)]} · {sec:.2f} с{note}".replace(
            ".", ","
        )
    if value is None:
        text = "Пропуск"
    elif delay >= 5:
        text = "Нет свежего значения"
    else:
        text = f"{value:.5g} {series.UNITS[series.PIDS.index(pid)]}"
    return f"{text}   ·   {t:.2f} с{age}".replace(".", ",")


class Gauge(W.QWidget):
    def __init__(self, theme, color):
        super().__init__()
        self.value = paragraph("", 15, "text")
        self.value.setStyleSheet(f"font-size:15px; font-weight:600; color:{color}")
        plot = self.plot = pg.PlotWidget(background=theme.card)
        plot.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
        plot.setFixedHeight(148)
        plot.setMinimumWidth(80)
        plot.setMenuEnabled(False)
        plot.hideButtons()
        plot.setMouseEnabled(x=False, y=False)
        plot.showGrid(x=True, y=True, alpha=0.16)
        for side in ("left", "bottom"):
            axis = plot.getAxis(side)
            axis.enableAutoSIPrefix(False)
            axis.setPen(theme.stroke)
            axis.setTextPen(theme.sub)
        plot.getAxis("left").setWidth(66)
        plot.setLabel("bottom", "Время от начала, с", color=theme.sub)
        self.curve = plot.plot(
            pen=pg.mkPen(color, width=2),
            antialias=True,
            symbol="o",
            symbolSize=4,
            symbolPen=None,
            symbolBrush=color,
        )
        self.marks = plot.plot(pen=pg.mkPen(theme.sub, style=C.Qt.DashLine))
        self.gaps = plot.plot(pen=None, symbol="x", symbolSize=9, symbolPen=theme.hot)
        self.setLayout(column(self.value, plot, gap=4))

    def show_series(self, pid, data, now, live):
        self.plot.setAccessibleName(
            f"{title(pid)}, {series.UNITS[series.PIDS.index(pid)]} по времени от начала записи"
        )
        self.value.setText(title(pid) + "     " + reading(pid, data, now, live))
        self.plot.setVisible(bool(data))
        axis = self.plot.getAxis("left")
        axis.setLabel(text=series.UNITS[series.PIDS.index(pid)])
        axis.setWidth(74)
        self.curve.setData(
            [t for t, _ in data],
            [float("nan") if v is None else v for _, v in data],
            connect="finite",
        )
        values = [v for _, v in data if v is not None]
        lo, hi = min(values, default=0), max(values, default=1)
        pad = max(1 if pid not in (16, 66) else 0.1, (hi - lo) * 0.12, abs(hi) * 0.02)
        self.plot.setRange(
            xRange=(0, max(1, now)), yRange=(lo - pad, hi + pad), padding=0
        )
        gaps = [t for t, v in data if v is None]
        self.gaps.setData(gaps, [lo] * len(gaps))
        self.marks.setData(
            [t for t in self.timestamps for _ in range(2)],
            [lo - pad, hi + pad] * len(self.timestamps),
            connect="pairs",
        )


class Panel(W.QScrollArea):
    def __init__(self, win, *, live=False):
        super().__init__()
        self.setObjectName("instruments")
        self.live = live
        self.settings = win.settings
        self.points = self.marks = ()
        self.start_render = 0
        self.now = 0
        self.setFrameShape(W.QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.block = select("panelAddress", {"": "Ожидаем данные"}, "", "Блок")
        self.preset = select(
            "panelSet",
            {n: n for n in ["По записи", *SETS, "Избранное"]},
            "Избранное" if favourites(self.settings) else "По записи",
            "Набор приборов",
        )
        self.edit = btn("Настроить")
        self.edit.setCheckable(True)
        self.tools = row((self.block, 1), (self.preset, 2), self.edit)
        self.status = paragraph("Ждём первых ответов…")
        self.sensors = W.QListWidget()
        self.sensors.setAccessibleName(
            "Избранное. Пробел меняет выбор, перетаскивание меняет порядок"
        )
        self.sensors.setDragDropMode(W.QAbstractItemView.InternalMove)
        self.sensors.setFixedHeight(153)
        self.sensors.setStyleSheet(
            f"QListWidget {{background:{win.theme.card}; color:{win.theme.text};border:1px solid {win.theme.stroke}}} QListWidget::item{{padding:5px}} QListWidget::item:selected{{background:{win.theme.field};color:{win.theme.amber}}}"
        )
        self.populate()
        self.editor = W.QWidget()
        self.editor.setLayout(
            column(
                paragraph(
                    "Отметьте приборы и перетащите их по списку. Первые два получат графики. Остальные покажут последние значения."
                ),
                self.sensors,
                row(
                    btn("Выше", lambda: self.move_item(-1)),
                    btn("Ниже", lambda: self.move_item(1)),
                    btn("Сбросить", self.reset),
                ),
            )
        )
        self.editor.hide()
        self.edit.toggled.connect(self.editor.setVisible)
        self.sensors.itemChanged.connect(self.save)
        self.sensors.model().rowsMoved.connect(self.save)
        self.block.currentIndexChanged.connect(self.render)
        self.preset.currentIndexChanged.connect(self.render)
        self.gauges = [
            Gauge(win.theme, color) for color in (win.theme.amber, win.theme.sky)
        ]
        self.more = paragraph("", 13, "text")
        self.notice = paragraph("", 13, "hot")
        self.notice.hide()
        body = W.QWidget()
        body.setLayout(
            column(self.tools, self.editor, self.status, *self.gauges, self.more, gap=9)
        )
        body.layout().insertWidget(0, self.notice)
        body.layout().addStretch()
        self.setWidget(body)
        body.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "tools"):
            self.tools.setDirection(
                W.QBoxLayout.TopToBottom
                if self.width() < 510
                else W.QBoxLayout.LeftToRight
            )

    def populate(self):
        chosen = favourites(self.settings)
        with C.QSignalBlocker(self.sensors):
            self.sensors.clear()
            for pid in dict.fromkeys((*chosen, *NUMERIC)):
                item = W.QListWidgetItem(title(pid))
                item.setData(C.Qt.UserRole, pid)
                item.setFlags(
                    (item.flags() | C.Qt.ItemIsUserCheckable) & ~C.Qt.ItemIsDropEnabled
                )
                item.setCheckState(C.Qt.Checked if pid in chosen else C.Qt.Unchecked)
                self.sensors.addItem(item)
        self.sensors.setCurrentRow(0)

    def move_item(self, step):
        i = self.sensors.currentRow()
        if 0 <= i + step < self.sensors.count() and i >= 0:
            self.sensors.insertItem(i + step, self.sensors.takeItem(i))
            self.sensors.setCurrentRow(i + step)
            self.save()

    def save(self):
        items = [self.sensors.item(i) for i in range(self.sensors.count())]
        self.settings.setValue(
            KEY,
            ",".join(
                str(item.data(C.Qt.UserRole))
                for item in items
                if item.checkState() == C.Qt.Checked
            ),
        )
        self.preset.setCurrentText("Избранное")
        self.render()

    def reset(self):
        self.settings.remove(KEY)
        self.populate()
        self.preset.setCurrentIndex(0)
        self.render()

    def ready(self):
        return monotonic() - self.start_render >= 0.24

    def update_points(self, points, marks, elapsed=None):
        self.points, self.marks = tuple(points), tuple(marks)
        self.now = max(
            elapsed or 0, points[-1]["t"] if points else 0, max(marks, default=0)
        )
        addresses = sorted({a for p in points for a in p["values"]})
        if addresses != [self.block.itemData(i) for i in range(self.block.count())]:
            old = self.block.currentData()
            with C.QSignalBlocker(self.block):
                self.block.clear()
                for a in addresses:
                    self.block.addItem("Блок " + a, a)
                if old in addresses:
                    self.block.setCurrentIndex(addresses.index(old))
        self.render()

    def render(self):
        self.start_render = monotonic()
        addr = self.block.currentData()
        channels = {}
        for p in self.points:
            if addr in p["values"] and p["pid"] in NUMERIC:
                channels.setdefault(p["pid"], []).append((p["t"], p["values"][addr]))
        name = self.preset.currentText()
        selected = (
            favourites(self.settings)
            if name == "Избранное"
            else SETS.get(name, tuple(channels))
        )
        selected = [pid for pid in selected if pid in NUMERIC]
        state = "Идёт запись" if self.live else "Сохранённые данные"
        missing = sum(v is None for data in channels.values() for _, v in data)
        message = f"{state}  ·  {self.now:.1f} с  ·  меток {len(self.marks)}  ·  пропусков {missing}".replace(
            ".", ","
        )
        if not self.points:
            message = (
                "Проверяем доступные датчики. Ждём первых ответов…"
                if self.live
                else "В этой записи нет показаний."
            )
        elif not selected:
            message += (
                "  ·  Выберите приборы" if channels else "  ·  Нет числовых рядов"
            )
        else:
            if missing:
                message += "  ·  × пропуск"
            if self.marks:
                message += "  ·  пунктир — метка"
        self.status.setText(message)
        for i, g in enumerate(self.gauges):
            g.setVisible(i < len(selected))
            if i < len(selected):
                g.timestamps = self.marks
                g.show_series(
                    selected[i], channels.get(selected[i], ()), self.now, self.live
                )
        self.more.setText(
            "\n".join(
                f"{title(pid)}    {reading(pid, channels.get(pid), self.now, self.live)}"
                for pid in selected[2:]
            )
        )
        self.more.setVisible(len(selected) > 2)


def show(win, doc, caption, parent):
    series.check_trace(doc)
    dlg = Dialog(win, "Приборная панель", wide=True)
    view = Panel(win)
    view.setMinimumHeight(max(220, min(530, win.height() - 230)))
    view.update_points(doc["points"], doc["marks"])
    from .dialogs import open_child

    open_child(parent, lambda: dlg.present(column(paragraph(caption), view), 684))
