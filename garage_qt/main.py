"""Главное окно. Прежняя библиотека SQLite используется без миграции."""

import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
import pyqtgraph as pg

from garage import PROFILES, __version__
from garage.library import Library
from garage.paths import ROOT
from garage.usb import UsbError
from .design import THEMES, btn, icon, label, row, style, confirm, details
from .drive import Drive
from .pages import Service, Configuration, Firmware, Reports
from .inspection import Inspections
from .adapter import Adapter

PAGES = (
    ("Проверка машин", "inspect", Inspections),
    ("Диагностика", "engine", Drive),
    ("Мониторинг", "plot", Drive),
    ("Обслуживание", "tool", Service),
    ("Конфигурация", "sliders", Configuration),
    ("Прошивки", "chip", Firmware),
    ("Отчёты", "report", Reports),
)


class Window(W.QMainWindow):
    def __init__(self, library, preferences, *, inspections=True):
        super().__init__()
        self.lib = library
        self.settings = C.QSettings(str(preferences), C.QSettings.IniFormat)
        self.theme = next(
            (p for p in THEMES if p.name == self.settings.value("theme")), THEMES[0]
        )
        self.smooth = self.settings.value("smooth", True, type=bool)
        self.drafts = {}
        self.page = 0 if inspections else 1
        self.active = None
        self.adapter = None
        self.load_car(library.last_profile())
        self.setWindowTitle(f"Garage {__version__}   •   Диагностика и обслуживание")
        self.setMinimumSize(960, 600)
        screen = self.screen().availableGeometry()
        self.resize(min(1320, screen.width() - 48), min(870, screen.height() - 52))
        self.redraw()

    def load_car(self, profile):
        self.car = self.lib.car(profile)
        trip, self.seconds, self.metric_index = self.car.position()
        self.trip = self.car.trip(trip)

    def save(self, snapshot=False):
        self.car.remember(
            self.trip.id, self.seconds, self.metric_index, snapshot=snapshot
        )

    def stop(self):
        if isinstance(self.active, Drive):
            self.active.pause()

    def switch(self, profile):
        if self.car.profile != profile:
            self.stop()
            self.save()
            self.load_car(profile)
            self.redraw()
        else:
            self.vehicles[profile].setChecked(True)

    def choose(self, trip, seconds=None, metric=0):
        self.stop()
        next_trip = self.car.trip(trip)
        seconds = next_trip.record.selected_s if seconds is None else seconds
        self.car.remember(trip, seconds, metric)
        self.trip, self.seconds, self.metric_index = next_trip, seconds, metric
        self.redraw()

    def change_theme(self, theme):
        if self.theme != theme:
            self.theme = theme
            self.settings.setValue("theme", theme.name)
            self.redraw()

    def navigate(self, page):
        self.page = page
        self.redraw()

    def redraw(self):
        self.stop()
        p = self.theme
        self.setStyleSheet(style(p))
        mark = G.QIcon(str(ROOT / "garage_qt" / "Garage.ico"))
        self.setWindowIcon(mark if not mark.isNull() else icon("garage", p.accent))
        old = self.takeCentralWidget()
        if old is not None:
            old.hide()
            old.deleteLater()
        base = W.QWidget()
        base.setObjectName("base")
        self.setCentralWidget(base)
        layout = row(gap=0)
        base.setLayout(layout)
        rail = W.QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(204)
        layout.addWidget(rail)
        nav = W.QVBoxLayout(rail)
        nav.setContentsMargins(13, 16, 13, 14)
        nav.setSpacing(4)
        logo = label("")
        logo.setPixmap(self.windowIcon().pixmap(36, 36))
        info = btn(__version__, self.about)
        info.setToolTip("О программе и лицензиях")
        info.setAccessibleName("О программе и лицензиях")
        info.setStyleSheet(
            "padding:1px 3px;color:#c1cbd9;background:transparent;font-size:12px;"
        )
        nav.addLayout(row(logo, label("Garage", "brand"), None, info))
        nav.addSpacing(11)
        nav.addWidget(label("АВТОМОБИЛЬ", "railtext"))
        self.vehicles = {}
        for profile, name in PROFILES.items():
            b = btn(name, lambda k=profile: self.switch(k))
            b.setObjectName("profile")
            b.setCheckable(True)
            b.setChecked(self.car.profile == profile)
            b.setIcon(icon("car", "#ffffff" if b.isChecked() else "#9aa8bb"))
            nav.addWidget(b)
            self.vehicles[profile] = b
        nav.addSpacing(9)
        nav.addWidget(label("РАЗДЕЛЫ", "railtext"))
        self.tabs = []
        for i, (name, symbol, _) in enumerate(PAGES):
            b = btn(name, lambda index=i: self.navigate(index))
            b.setObjectName("nav")
            b.setIconSize(C.QSize(19, 19))
            b.setIcon(icon(symbol, p.contrast if self.page == i else "#b1bdcb"))
            b.setCheckable(True)
            b.setChecked(self.page == i)
            self.tabs.append(b)
            nav.addWidget(b)
        nav.addStretch()
        nav.addWidget(label("ОФОРМЛЕНИЕ", "railtext"))
        self.theme_menu = btn(p.name + "    ▾")
        self.theme_menu.setStyleSheet(
            "text-align:left;background:#243143;border:0;color:white;"
        )
        self.theme_menu.setIcon(
            icon("sliders", p.accent if p != THEMES[1] else "#82b5ff")
        )
        self.theme_menu.clicked.connect(self.pick_theme)
        nav.addWidget(self.theme_menu)
        main = W.QVBoxLayout()
        main.setContentsMargins(21, 17, 21, 10)
        main.setSpacing(13)
        layout.addLayout(main, 1)
        title = label(PAGES[self.page][0], "title")
        badge = label(
            "Локальный журнал" if not self.page else "Симулятор  ·  Учебные данные",
            "badge",
        )
        usb = btn("USB ELM327", self.open_usb, primary=self.page == 0)
        usb.setIcon(icon("usb", p.contrast if not self.page else p.text))
        main.addLayout(row(title, badge, None, usb, gap=13))
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(W.QFrame.NoFrame)
        main.addWidget(self.scroll, 1)
        self.status = label("", "muted")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(C.Qt.TextSelectableByMouse)
        main.addWidget(self.status)
        self.notify("")
        self.active = PAGES[self.page][2](self)
        self.active.setObjectName("base")
        self.scroll.setWidget(self.active)

    def about(self):
        self.stop()
        notices = ROOT / "NOTICE.txt"
        if not notices.is_file():
            notices = ROOT / "THIRD_PARTY_NOTICES.md"
        text = f"Garage {__version__}  ·  Локальная диагностика и обслуживание\n\n"
        if notices.is_file():
            text += notices.read_text(encoding="utf-8")
        details(self, "О программе и лицензиях", text)

    def pick_theme(self):
        menu = W.QMenu(self)
        for t in THEMES:
            swatch = G.QPixmap(14, 14)
            swatch.fill(G.QColor(t.accent))
            action = menu.addAction(G.QIcon(swatch), t.name)
            action.triggered.connect(lambda _, v=t: self.change_theme(v))
        menu.exec(self.theme_menu.mapToGlobal(C.QPoint(0, -menu.sizeHint().height())))
        menu.deleteLater()

    def notify(self, text):
        self.status.setText(
            text
            or f"{PROFILES[self.car.profile]}     /     Локальные данные     /     Без подключения к автомобилю"
        )

    def open_usb(self):
        self.stop()
        if self.adapter is not None:
            return
        dlg = Adapter(self)
        self.adapter = dlg
        dlg.finished.connect(self.finished_usb)
        dlg.open()

    def finished_usb(self, _):
        dlg = self.adapter
        self.adapter = None
        dlg.deleteLater()
        if isinstance(self.active, Inspections):
            self.active.refresh()

    def closeEvent(self, event):
        if self.adapter is not None:
            self.adapter.reject()
            if self.adapter is not None:
                event.ignore()
                return
        self.stop()
        try:
            self.save()
        except sqlite3.Error:
            if not confirm(
                self,
                "Закрытие Garage",
                "Не удалось сохранить позицию. Закрыть программу без сохранения позиции?",
            ):
                event.ignore()
                return
        self.settings.sync()
        event.accept()


def run(path, *, inspections=False):
    app = W.QApplication.instance() or W.QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setApplicationName("Garage")
    app.setOrganizationName("Garage")
    pg.setConfigOptions(antialias=True, useOpenGL=False)
    translations = []
    for name in ("qtbase", "qt"):
        translator = C.QTranslator()
        if translator.load(
            name + "_ru", C.QLibraryInfo.path(C.QLibraryInfo.TranslationsPath)
        ):
            app.installTranslator(translator)
            translations.append(translator)
    with closing(Library(path)) as db:
        window = Window(
            db, Path(path).with_name("display.ini"), inspections=inspections
        )
        old_hook = sys.excepthook

        def report(kind, exc, tb):
            if isinstance(exc, (ValueError, UsbError)):
                message = str(exc)
            elif isinstance(exc, FileExistsError):
                message = "Файл уже существует. Выберите новое имя."
            elif isinstance(exc, (OSError, sqlite3.Error)):
                message = "Не удалось открыть или сохранить данные. Проверьте путь и права доступа."
            else:
                if sys.stderr is not None:
                    old_hook(kind, exc, tb)
                message = "Действие не завершено. Проверьте выбранные данные."
            box = W.QMessageBox(
                W.QMessageBox.Warning,
                "Garage",
                message,
                parent=app.activeModalWidget() or window,
            )
            box.setTextFormat(C.Qt.PlainText)
            box.exec()

        sys.excepthook = report
        try:
            window.show()
            return app.exec()
        finally:
            sys.excepthook = old_hook
