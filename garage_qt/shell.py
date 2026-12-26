"""Постоянные области окна. На узком экране меню перемещается вниз."""

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from .design import column, row, THEMES
from .simulation import METHODS
from .widgets import Action, Ink, box, mark, text, tint, widget

PAGES = {
    "home": ("Обзор", "overview"),
    "diag": ("Диагностика", "diag"),
    "monitor": ("Мониторинг", "pulse"),
    "history": ("История", "clock"),
    "care": ("Обслуживание", "tool"),
    "reports": ("Отчёты", "file"),
    "tune": ("Конфигурация", "sliders"),
    "fw": ("Прошивки ЭБУ", "chip"),
    "assistant": ("Помощник", "spark"),
    "settings": ("Настройки", "settings"),
}
GROUPS = (
    ("АВТОМОБИЛЬ", ("home", "diag", "monitor")),
    ("ЖУРНАЛ", ("history", "care", "reports")),
    ("ИНСТРУМЕНТЫ", ("tune", "fw", "assistant")),
)


class Navigation(Action):
    def __init__(self, win, key, height, bottom=False):
        title, self.symbol = PAGES.get(key, ("Ещё", "dots"))
        self.key, self.bottom = key, bottom
        super().__init__(
            "nav:" + key,
            title,
            win.more if key == "more" else lambda: win.navigate(key),
            height,
        )
        self.setCheckable(True)

    def draw(self, p, t, w, h):
        win = self.window()
        m = win.metrics
        active = self.isChecked()
        color = t.amber if active else t.text if self.underMouse() else t.sub
        if self.bottom:
            mark(p, self.symbol, color, (w - 22) / 2, 19, 22)
            size = 9 if m.width <= 380 else 10 if m.phone else 11
            text(p, w / 2, 42, self.text(), color, size, active, align="center")
            return
        if active or self.underMouse():
            box(
                p,
                self.rect(),
                10,
                tint(t.amber if active else t.sub, 0.11 if active else 0.07),
            )
        pad = 12 if m.narrow else 14 if m.wide else 13
        mark(p, self.symbol, color, pad, h / 2, 19)
        text(
            p,
            pad + (29 if m.narrow else 31),
            h / 2,
            self.text(),
            color,
            13 if m.narrow else 15 if m.wide else 14,
            active,
            0 if m.narrow or m.wide else -0.26,
        )
        if self.key == "diag" and win.demo and win.demo.issues:
            box(p, C.QRectF(w - pad - 19, h / 2 - 9, 19, 18), 7, tint(t.amber, 0.1))
            text(
                p,
                w - pad - 9.5,
                h / 2,
                str(len(win.demo.issues)),
                t.amber,
                11,
                True,
                align="center",
            )


class Tool(Action):
    def draw(self, p, t, w, h):
        win, name = self.window(), self.objectName()
        m = win.metrics
        y = h / 2
        if name == "logo":
            mark(p, "garage", t.amber, 0 if m.mobile else 13, y, 26 if m.mobile else 31)
            text(
                p,
                32 if m.mobile else 54,
                y,
                "Garage",
                t.text,
                21 if m.mobile else 25,
                True,
                -1,
            )
        elif name == "privacy":
            mark(p, "shield", t.sub, 13, y + 4, 17)
            text(
                p,
                40,
                y + 4,
                "Учебные данные" if win.in_demo else "Локальные данные",
                t.sub,
                11,
            )
        elif name == "connection":
            live = win.lab.live
            color = t.mint if live else t.sub
            x = 4 if m.phone else 0
            box(p, C.QRectF(x - 4, y - 7.5, 15, 15), 8, tint(color, 0.12))
            box(p, C.QRectF(x, y - 3.5, 7, 7), 4, color)
            x += 17
            if not m.phone:
                title = (
                    "ELM327 · " + METHODS[win.lab.endpoint.method]
                    if live
                    else "Запись из истории"
                    if win.archive
                    else "Подключить адаптер"
                )
                x += text(p, x, y, title, t.text, 12 if m.mobile else 13, True) + 10
                if live and not m.mobile and x + 105 < w:
                    x += text(p, x, y, "Подключён", t.sub, 13) + 10
            mark(p, "down", t.sub, x, y, 13 if m.phone else 15)
        elif name == "demo":
            box(p, self.rect(), 18, tint(t.sky, 0.09), tint(t.sky, 0.22))
            color = t.text if self.underMouse() else t.sky
            mark(p, "flask", color, 11 if m.phone else 14, y, 16)
            text(
                p,
                32 if m.phone else 37,
                y,
                "Демо" if m.mobile else "Демо-режим",
                color,
                12,
                True,
            )
            mark(p, "down", color, w - 28, y, 15)
        else:
            if self.underMouse():
                box(p, self.rect(), 10, tint(t.sub, 0.09))
            symbol = (
                ("moon" if t == THEMES[1] else "sun") if name == "themeQuick" else name
            )
            mark(p, symbol, t.sub, (w - 20) / 2, y, 20)
            if name == "bell" and (
                any(win.lab.book.reminders(win.lab.cards))
                if win.in_demo
                else win.owner_reminders
            ):
                box(p, C.QRectF(w - 17, 8, 8, 8), 4, t.amber, t.bg)


class Border(W.QWidget):
    def __init__(self, edge, layout):
        super().__init__()
        self.setObjectName(edge)
        self.setLayout(layout)

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            name = self.objectName()
            t = self.window().theme
            p.fillRect(self.rect(), G.QColor(t.bg if name == "top" else t.rail))
            p.setPen(G.QColor(t.rule))
            if name == "rail":
                p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
            else:
                y = self.height() - 1 if name == "top" else 0
                p.drawLine(0, y, self.width(), y)


class Shell:
    def __init__(self, win):
        self.win = win
        self.top = Border("top", row(gap=6))
        self.rail = Border("rail", column(gap=0))
        self.bottom = Border("navBottom", row(gap=2))
        self.bottom.layout().setContentsMargins(7, 6, 7, 5)
        self.mobile = {}
        for key in ("home", "diag", "monitor", "history", "more"):
            item = self.mobile[key] = Navigation(win, key, 56, True)
            self.bottom.layout().addWidget(item, 1)
        self.menu = W.QScrollArea()
        self.menu.setFrameShape(W.QFrame.NoFrame)
        self.menu.setVerticalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        self.menu.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        self.menu.setWidgetResizable(True)
        self.menu.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;}"
        )
        self.menu.viewport().setAutoFillBackground(False)
        self.rail.layout().addWidget(self.menu, 1)
        nav = column(gap=0)
        self.brand = Tool("logo", "Garage", lambda: win.navigate("home"))
        nav.addWidget(self.brand)
        self.tabs = {}
        self.groups = []
        for title, keys in GROUPS:
            group = Ink(title, 10, 15, "faint", True, 1.28)
            container = widget(column(group))
            nav.addWidget(container)
            self.groups.append(container)
            for key in keys:
                nav.addSpacing(1)
                item = self.tabs[key] = Navigation(win, key, 39)
                nav.addWidget(item)
                nav.addSpacing(1)
        nav.addStretch()
        self.menu.setWidget(widget(nav))
        self.menu.widget().setAutoFillBackground(False)
        self.tabs["settings"] = Navigation(win, "settings", 39)
        self.rail.layout().addWidget(self.tabs["settings"])
        self.rule = W.QFrame()
        self.rule.setFixedHeight(1)
        self.privacy = Tool("privacy", "Сведения о данных", win.help_page, 37)
        self.foot = widget(column(self.rule, self.privacy, gap=11))
        self.foot.layout().setContentsMargins(0, 11, 0, 0)
        self.rail.layout().addWidget(self.foot)
        self.small_logo = Tool("logo", "Garage", lambda: win.navigate("home"), 37, 102)
        self.connection = Tool(
            "connection", "Подключить адаптер", win.connection, 37, 240
        )
        self.scenarios = Tool("demo", "Демо-режим", win.scenarios, 36, 155)
        self.divider = W.QFrame()
        self.divider.setFixedSize(1, 21)
        self.quick = Tool("themeQuick", "Сменить тему", win.quick_theme, 37, 37)
        self.bell = Tool("bell", "Напоминания", win.reminder, 37, 37)
        self.help = Tool("help", "Справка", win.help_page, 37, 37)
        for item in (self.quick, self.bell, self.help):
            item.setToolTip(item.text())
        bar = self.top.layout()
        bar.addWidget(self.small_logo)
        self.leading = W.QSpacerItem(0, 0, W.QSizePolicy.Fixed, W.QSizePolicy.Minimum)
        bar.addItem(self.leading)
        bar.addWidget(self.connection)
        self.trailing = W.QSpacerItem(
            0, 0, W.QSizePolicy.Expanding, W.QSizePolicy.Minimum
        )
        bar.addItem(self.trailing)
        bar.addWidget(self.scenarios)
        self.separator = widget(row(self.divider))
        self.separator.layout().setContentsMargins(5, 0, 5, 0)
        for item in (self.separator, self.quick, self.bell, self.help):
            bar.addWidget(item)

    def resize(self, m):
        self.rail.setVisible(not m.mobile)
        self.rail.setFixedWidth(m.rail)
        pad = 10 if m.narrow else 14
        self.rail.layout().setContentsMargins(pad, 0, pad + 1, 14)
        self.brand.setFixedHeight(62 if m.compact else 79)
        short = m.height < 593
        for index, group in enumerate(self.groups):
            group.layout().setContentsMargins(
                13,
                4 if short and index else 14 if m.compact else 21,
                0,
                4 if short and index else 7 if m.compact else 9,
            )
        for i, item in enumerate(self.tabs.values()):
            item.setFixedHeight(
                32 if short and i else 39 if m.compact else 47 + i % 2 if m.wide else 43
            )
        self.foot.setVisible(m.height >= 650)
        self.top.setFixedHeight(61 if m.compact or m.mobile else 71)
        self.top.layout().setContentsMargins(m.gutter, 0, m.gutter, 1)
        self.top.layout().setSpacing(4 if m.phone else 6)
        self.small_logo.setVisible(m.mobile)
        self.leading.changeSize(
            0, 0, W.QSizePolicy.Expanding if m.mobile else W.QSizePolicy.Fixed
        )
        self.trailing.changeSize(
            0, 0, W.QSizePolicy.Fixed if m.mobile else W.QSizePolicy.Expanding
        )
        self.top.layout().invalidate()
        self.connection.setFixedWidth(35 if m.phone else 204 if m.mobile else 240)
        self.scenarios.setFixedWidth(98 if m.phone else 104 if m.mobile else 155)
        self.bell.setFixedWidth(31 if m.phone else 37)
        for item in (self.separator, self.quick, self.help):
            item.setVisible(not m.mobile)
        self.bottom.setVisible(m.mobile)
        self.bottom.setFixedHeight(67 if m.phone else 68)
        for item in self.mobile.values():
            item.setFixedHeight(56 if m.phone else 57)

    def refresh(self):
        win = self.win
        self.rule.setStyleSheet(f"background:{win.theme.rule}")
        self.divider.setStyleSheet(f"background:{win.theme.stroke}")
        self.connection.setFixedWidth(
            35
            if win.metrics.phone
            else 204
            if win.metrics.mobile
            else 330
            if win.lab.live and win.lab.endpoint.method != "usb"
            else 240
        )
        self.connection.setAccessibleName(
            "Учебное соединение" if win.lab.live else "Подключить адаптер"
        )
        self.scenarios.setToolTip(
            "Сценарии и выход из демо"
            if win.in_demo
            else "Открыть демо Renault Logan II"
        )
        for group in (self.tabs, self.mobile):
            for key, item in group.items():
                item.setChecked(
                    win.page == key or (key == "more" and win.page not in group)
                )
        for parent in (self.rail, self.top, self.bottom):
            parent.update()
            for item in parent.findChildren(W.QWidget):
                item.update()
