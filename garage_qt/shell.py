"""Постоянные области окна. На узком экране меню перемещается вниз."""

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from garage import APP_NAME
from .design import column, row, draw_brand
from .widgets import Action, Ink, box, mark, measure, text, tint, widget

PAGES = {
    "home": ("Обзор", "overview"),
    "diag": ("Диагностика", "diag"),
    "monitor": ("Мониторинг", "pulse"),
    "history": ("История", "clock"),
    "care": ("Обслуживание", "tool"),
    "reports": ("Отчёты", "file"),
    "tune": ("Возможности", "sliders"),
    "fw": ("Блоки и версии ПО", "chip"),
    "settings": ("Настройки", "settings"),
}
GROUPS = (
    ("АВТОМОБИЛЬ", ("home", "diag", "monitor")),
    ("ЖУРНАЛ", ("history", "care", "reports")),
    ("ИНСТРУМЕНТЫ", ("tune", "fw")),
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
        if self.key == "diag" and diagnostic_count(win):
            box(p, C.QRectF(w - pad - 19, h / 2 - 9, 19, 18), 7, tint(t.amber, 0.1))
            text(
                p,
                w - pad - 9.5,
                h / 2,
                str(diagnostic_count(win)),
                t.amber,
                11,
                True,
                align="center",
            )


def diagnostic_count(win):
    """Счётчик относится только к открытой проверке в диагностике."""
    if not win.demo or win.page in ("history", "tune", "settings"):
        return 0
    if win.target_sid is not None and win.target_sid != win.demo.session:
        return 0
    if win.target_car is not None and win.target_car != win.demo.vehicle_id:
        return 0
    return len(win.demo.issues)


def source(win):
    """Текущая страница и активный канал могут относиться к разным машинам."""
    if win.in_demo:
        if win.demo and win.demo.partial:
            return ("Демо · Обрыв", "hot")
        if win.archive:
            return ("Демо · Архив", "sky")
        if win.lab.live:
            return ("Демо · Симулятор", "violet")
        return ("Демо · Нет связи", "violet")
    if win.page == "diag" and win.diagnosis:
        study = win.diagnosis[0]
        if study.origin == "file":
            return ("Из файла", "sky")
        if study.origin == "journal":
            return ("Журнал USB", "sky")
    if (
        win.page == "history"
        and getattr(win.active, "detail", False)
        and win.selection.origin == "file"
    ):
        return ("Из файла", "sky")
    if win.library_page:
        return ("Учебные данные", "violet")
    if (
        win.page not in ("home", "settings", "history", "care")
        and win.selection.sid is not None
    ):
        return ("Из файла" if win.selection.origin == "file" else "Журнал USB", "sky")
    if win.page == "history" or win.workspace and win.page != "tune":
        return ("Локальный журнал", "sky")
    return ("Нет подключения", "sub")


class Tool(Action):
    def draw(self, p, t, w, h):
        win, name = self.window(), self.objectName()
        m = win.metrics
        y = h / 2
        if name == "logo":
            start = 0 if m.mobile else 10
            width = 32 if m.mobile else 40
            x = start + width + (7 if m.mobile else 9)
            size = 17 if m.mobile else 25
            while size > 12 and measure(APP_NAME, size, True, -0.75) > w - x - 3:
                size -= 1
            draw_brand(p, start, y, width)
            x += text(p, x, y, "Garage ", t.text, size, True, -0.75)
            text(p, x, y, "Lab", t.amber, size, True, -0.75)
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
            title, tone = source(win)
            if m.phone or w < 177:
                title = {
                    "Нет подключения": "Нет связи",
                    "Демо · Симулятор": "Демо",
                    "Локальный журнал": "Журнал",
                }.get(title, title)
            color = getattr(t, tone)
            box(p, self.rect(), 10, tint(color, 0.13 if self.underMouse() else 0.075))
            mark(
                p,
                "flask" if tone == "violet" else "clock" if tone == "sky" else "plug",
                color,
                9,
                y,
                16,
            )
            if w > 104:
                text(
                    p,
                    27 if w < 124 else 32,
                    y,
                    title,
                    color,
                    12 if m.mobile else 13,
                    True,
                    limit=w - (46 if w < 124 else 55),
                )
            mark(p, "down", color, w - 19, y, 13)
        elif name == "demo":
            box(p, self.rect(), 18, tint(t.sky, 0.09), tint(t.sky, 0.22))
            color = t.text if self.underMouse() else t.sky
            mark(p, "flask", color, 11 if m.phone else 14, y, 16)
            text(
                p,
                32 if m.phone else 37,
                y,
                ("Меню" if win.in_demo else "Демо")
                if m.phone
                else ("Сценарии" if win.in_demo else "Демо")
                if m.mobile
                else ("Сценарии и выход" if win.in_demo else "Демо-режим"),
                color,
                12,
                True,
            )
            mark(p, "down", color, w - 28, y, 15)
        else:
            if self.underMouse():
                box(p, self.rect(), 10, tint(t.sub, 0.09))
            symbol = name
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
        self.brand = Tool("logo", APP_NAME, lambda: win.navigate("home"))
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
        self.small_logo = Tool("logo", APP_NAME, lambda: win.navigate("home"), 37, 135)
        self.connection = Tool(
            "connection", "Подключить адаптер", win.connection, 37, 240
        )
        self.scenarios = Tool("demo", "Демо-режим", win.scenarios, 36, 155)
        self.divider = W.QFrame()
        self.divider.setFixedSize(1, 21)
        self.bell = Tool("bell", "Напоминания", win.reminder, 37, 37)
        self.help = Tool("help", "Справка", win.help_page, 37, 37)
        for item in (self.bell, self.help):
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
        from .owner import mode_box

        self.mode = mode_box(win, "viewMode")
        bar.addWidget(self.mode)
        bar.addWidget(self.scenarios)
        self.separator = widget(row(self.divider))
        self.separator.layout().setContentsMargins(5, 0, 5, 0)
        for item in (self.separator, self.bell, self.help):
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
        self.small_logo.setVisible(m.mobile and not m.phone)
        self.leading.changeSize(
            0, 0, W.QSizePolicy.Expanding if m.mobile else W.QSizePolicy.Fixed
        )
        self.trailing.changeSize(
            0, 0, W.QSizePolicy.Fixed if m.mobile else W.QSizePolicy.Expanding
        )
        self.top.layout().invalidate()
        self.scenarios.setFixedWidth(98 if m.phone else 122 if m.mobile else 187)
        self.connection.setFixedWidth(
            min(268, m.inner - 150) if m.phone else 252 if m.mobile else 320
        )
        self.mode.setFixedWidth(128 if m.phone else 156)
        if m.phone:
            self.connection.setFixedWidth(max(36, min(196, m.inner - 248)))
        elif m.mobile:
            self.connection.setFixedWidth(max(65, min(246, m.inner - 482)))
        else:
            self.connection.setFixedWidth(max(100, min(320, m.inner - 477)))
        self.bell.setVisible(not m.phone)
        self.bell.setFixedWidth(31 if m.phone else 37)
        for item in (self.separator, self.help):
            item.setVisible(not m.mobile)
        self.bottom.setVisible(m.mobile)
        self.bottom.setFixedHeight(67 if m.phone else 68)
        for item in self.mobile.values():
            item.setFixedHeight(56 if m.phone else 57)

    def refresh(self):
        win = self.win
        with C.QSignalBlocker(self.mode):
            self.mode.setCurrentIndex(int(win.expert))
        for key in ("fw", "tune", "reports"):
            self.tabs[key].setVisible(win.expert)
        self.groups[-1].setVisible(win.expert)
        self.rule.setStyleSheet(f"background:{win.theme.rule}")
        self.divider.setStyleSheet(f"background:{win.theme.stroke}")
        title, _ = source(win)
        self.connection.setAccessibleName(title + " · Подключение")
        self.connection.setToolTip(title + " · Открыть подключение")
        self.scenarios.setAccessibleName(
            "Сценарии и выход из демо"
            if win.in_demo
            else "Открыть демо Renault Logan II"
        )
        self.scenarios.setToolTip(
            "Сценарии и выход из демо"
            if win.in_demo
            else "Открыть демо Renault Logan II"
        )
        active_page = "diag" if win.page == "reports" and not win.expert else win.page
        for group in (self.tabs, self.mobile):
            for key, item in group.items():
                if key == "diag":
                    title = PAGES[key][0]
                    if win.demo:
                        title += " · " + win.demo.name
                        if diagnostic_count(win):
                            title += f" · Кодов {diagnostic_count(win)}"
                    item.setAccessibleName(title)
                    item.setToolTip(title)
                item.setChecked(
                    active_page == key or (key == "more" and active_page not in group)
                )
        for parent in (self.rail, self.top, self.bottom):
            parent.update()
            for item in parent.findChildren(W.QWidget):
                item.update()
