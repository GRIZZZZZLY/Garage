"""Настольное окно Garage Lab. Учебная сцена изолирована от библиотеки и журнала USB."""

import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
import pyqtgraph as pg

from garage import APP_NAME, PROFILES, __version__
from garage import engine_log
from garage.library import Library
from garage.paths import ROOT
from garage.usb import UsbError
from .design import (
    THEMES,
    btn,
    label,
    row,
    column,
    style,
    confirm,
    details,
    register_fonts,
    responsive,
    reflow,
)
from .drive import Drive
from .diagnosis import Diagnosis
from .diagnostic_widgets import issue_dialog
from .study import Study, Selection
from .pages import Service, Configuration, Firmware, Reports
from .inspection import Inspections
from .history_view import History
from .history_forms import edit_card, compare
from .adapter import Adapter, Wizard, connected, failure
from .simulation import Simulation, Endpoint, METHODS
from .preferences import cases, help_page, identify, settings
from .dialogs import fields_style
from .overview import Overview
from .overview_data import latest
from .shell import Shell, PAGES
from .widgets import Layout, widget
from .scenes import Sheet, Preview
from .plots import Chart

LEGACY = {
    "diag": Drive,
    "monitor": Drive,
    "care": Service,
    "tune": Configuration,
    "fw": Firmware,
    "reports": Reports,
}


class JournalResult(C.QObject):
    ready = C.Signal(int, object, str)


class ReadLatest(C.QRunnable):
    def __init__(self, generation):
        super().__init__()
        self.generation = generation
        self.result = JournalResult()

    def run(self):
        try:
            from garage.service import Book
            from garage import history

            from garage.codes import catalog

            catalog()  # Проверка ресурса и подготовка поиска вне потока окна.
            row = latest()
            book = Book()
            cards = history.catalog()[0] if book.rows else {}
            reminders = [
                (key, vehicle, cards[vehicle].name + " · " + job.name, text)
                for key, vehicle, job, text in book.reminders(cards)
            ]
        except (UsbError, OSError, sqlite3.Error):
            self.result.ready.emit(
                self.generation,
                None,
                "Не удалось открыть журнал USB. Проверьте файл и права доступа.",
            )
        else:
            self.result.ready.emit(self.generation, (row, reminders), "")


class Window(W.QMainWindow):
    def __init__(self, library, preferences, *, inspections=True):
        register_fonts()
        super().__init__()
        self.lib = library
        self.settings = C.QSettings(str(preferences), C.QSettings.IniFormat)
        # Старые display.ini могут содержать названия прежних палитр.
        from .owner import preference

        self.details_only = False
        self.expert = preference(self.settings)
        self.settings.setValue("viewMode", "expert" if self.expert else "owner")
        self.deferred_mode = None
        self.review_symptom = ""
        self.return_details = None
        self.theme = THEMES[0]
        self.dense = self.settings.value("dense", False, type=bool)
        self.initial_scale = str(self.settings.value("uiScale", "100"))
        self.report_options = {}
        self.demo_reviews = {}
        self.review_goal = "quick"
        self.demo_report = None
        self.timeline_zero = self.settings.value("fromZero", False, type=bool)
        self.chart_only = False
        self.history_facets = {}
        self.history_page = {}
        self.spending_period = "all"
        self.smooth = self.settings.value("smooth", True, type=bool)
        self.owner_reminders = []
        self.lab = Simulation()
        self.pairs = {}
        self.category = "Все"
        self.history_focus = None
        self.shop = False
        self.short_report = False
        self.selection = Selection()
        self.closing_usb = False
        self.library_page = False
        self.workspace = None
        self.target_car = None
        self.target_sid = None
        self.config_tab = "functions"
        self.training_config = {}
        self.config_profile = None
        self.config_path = Path(preferences).parent / "virtual.sqlite3"
        self.history_filter = {True: ("", "all"), False: ("", "all")}
        self.diagnosis = None
        self.previous = self.care_example = None
        self.method = self.settings.value("prefMethod", "usb")
        if self.method not in METHODS:
            self.method = "usb"
        self.private = self.settings.value("privacyPref", False, type=bool)
        self.drafts = {}
        self.page = "home"
        self.active = self.adapter = self.sheet = self.demo = None
        self.archive = False
        self.demo_metric = 0
        self.generation = 0
        self.loading = False
        self.keyboard_focus = False
        self.load_car(library.last_profile())
        self.setWindowTitle(
            f"{APP_NAME} {__version__}   •   Диагностика и обслуживание"
        )
        self.setWindowIcon(G.QIcon(str(ROOT / "garage_qt" / "Garage.ico")))
        self.setMinimumSize(360, 360)
        screen = self.screen().availableGeometry()
        default = C.QSize(1320, 870)
        size = self.settings.value("windowSize", default, type=C.QSize)
        self.resize(size.boundedTo(screen.size() - C.QSize(32, 54)))
        self.metrics = Layout(self.width(), self.height(), self.dense)
        self.shell = Shell(self)
        self.tabs = self.shell.tabs
        self.stack = W.QStackedWidget()
        self.normal, self.training = W.QScrollArea(), W.QScrollArea()
        for scroll in (self.normal, self.training):
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(W.QFrame.NoFrame)
            scroll.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Ignored)
            self.stack.addWidget(scroll)
        self.status = label("", "muted", True)
        self.status.setTextInteractionFlags(C.Qt.TextSelectableByMouse)
        self.scroll = self.normal
        main = column(
            self.shell.top, (self.stack, 1), self.status, self.shell.bottom, gap=0
        )
        base = widget(row(self.shell.rail, main, gap=0), "base")
        self.setCentralWidget(base)
        self.shell.resize(self.metrics)
        self.apply_theme()
        self.redraw()
        W.QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, event):
        kind = event.type()
        if (
            kind == C.QEvent.KeyPress
            and event.key() == C.Qt.Key_M
            and event.modifiers() == C.Qt.ControlModifier
            and isinstance(obj, W.QWidget)
            and obj.window() in (self, self.sheet, self.adapter)
        ):
            self.set_mode(not self.expert)
            return True
        if (
            kind in (C.QEvent.KeyPress, C.QEvent.MouseButtonPress)
            and isinstance(obj, W.QWidget)
            and obj.window() == self
        ):
            self.keyboard_focus = kind == C.QEvent.KeyPress
            if (
                self.keyboard_focus
                and event.key() in (C.Qt.Key_PageDown, C.Qt.Key_PageUp)
                and (
                    self.page in ("home", "history")
                    or isinstance(self.active, Diagnosis)
                )
            ):
                bar = self.scroll.verticalScrollBar()
                bar.setValue(
                    bar.value()
                    + bar.pageStep() * (1 if event.key() == C.Qt.Key_PageDown else -1)
                )
                return True
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "shell"):
            return
        m = Layout(self.width(), self.height(), self.dense)
        if self.metrics == m:
            return
        self.metrics = m
        self.shell.resize(m)
        self.shell.refresh()
        self.reflow_library()
        if (
            self.page in ("home", "settings")
            or getattr(self.active, "modern", False)
            or isinstance(self.active, (Diagnosis, History))
            or (isinstance(self.active, Inspections) and not self.active.detail)
        ):
            self.redraw(preserve=True)

    def reflow_library(self):
        for area in (self.normal, self.training):
            content = area.widget()
            if content and (
                content.property("library") or isinstance(content, Inspections)
            ):
                for line in content.findChildren(W.QBoxLayout):
                    if line.property("breakpoint"):
                        reflow(line, self.metrics.inner)

    def set_mode(self, expert):
        if self.adapter:
            self.deferred_mode = expert
            self.adapter.note.setText(
                "Представление изменится после закрытия окна подключения. Остановка доступна."
            )
            self.shell.refresh()
            return
        if self.expert == expert:
            return
        self.details_only = False
        self.expert = expert
        self.settings.setValue("viewMode", "expert" if expert else "owner")
        self.settings.sync()
        self.shell.refresh()
        if self.sheet:
            if hasattr(self.sheet, "mode_changed"):
                self.sheet.mode_changed()
            self.sheet.finished.connect(self.refresh_mode)
        else:
            self.refresh_mode()

    def refresh_mode(self, *_):
        if self.sheet:
            return
        if self.page in ("home", "diag", "settings") and not self.library_page:
            self.redraw(preserve=True)
        elif self.page in ("fw", "tune", "reports") and not self.expert:
            self.return_details = (self.page, self.target_sid, self.target_car)
            if (
                self.target_sid
                and not self.in_demo
                and self.target_sid != self.selection.sid
            ):
                self.open_session(self.target_sid)
            else:
                self.navigate("diag")

    def set_density(self, dense):
        self.settings.setValue("dense", dense)
        self.dense = dense
        self.metrics = Layout(self.width(), self.height(), dense)
        self.shell.resize(self.metrics)
        self.redraw(preserve=True)

    def load_car(self, profile):
        self.car = self.lib.car(profile)
        trip, self.seconds, self.metric_index = self.car.position()
        self.trip = self.car.trip(trip)

    def save(self, snapshot=False):
        if (
            self.in_demo
            and not snapshot
            and self.car.position() == (self.trip.id, self.seconds, self.metric_index)
        ):
            return
        self.car.remember(
            self.trip.id, self.seconds, self.metric_index, snapshot=snapshot
        )

    def stop(self, finish=True):
        if hasattr(self.active, "timeline"):
            self.active.account_time()
            self.active.timer.stop()
            if finish:
                self.active.timeline.finish()
        if isinstance(self.active, Drive):
            self.active.pause()

    def switch(self, profile):
        if not self.in_demo and self.car.profile != profile:
            self.stop()
            self.save()
            self.diagnosis = None
            self.load_car(profile)
            self.redraw()

    def choose(self, trip, seconds=None, metric=0):
        self.stop()
        next_trip = self.car.trip(trip)
        seconds = next_trip.record.selected_s if seconds is None else seconds
        self.car.remember(trip, seconds, metric)
        self.diagnosis = None
        self.trip, self.seconds, self.metric_index = next_trip, seconds, metric
        self.redraw()

    def apply_theme(self):
        self.setStyleSheet(
            style(self.theme) + f"QFrame#rule {{background:{self.theme.rule};}}"
        )
        self.shell.refresh()

    def change_theme(self, theme):
        if self.theme != theme:
            self.theme = theme
            self.apply_theme()
            for chart in self.stack.findChildren(Chart):
                chart.recolor(theme)
            for drive in self.stack.findChildren(Drive):
                if drive.large:
                    drive.current.setStyleSheet(
                        f"color:{theme.colors[drive.chart.metric_index]}"
                    )
                else:
                    for i, value in enumerate(drive.values):
                        value.setStyleSheet(f"color:{theme.colors[i]}")
            if (
                getattr(self.active, "modern", False)
                or isinstance(self.active, (Diagnosis, History))
                or (isinstance(self.active, Inspections) and not self.active.detail)
                or self.page == "home"
                and self.demo
                and (self.demo.partial or not self.demo.linked)
            ):
                self.redraw(preserve=True)
            self.active.update()
            for item in self.active.findChildren(W.QWidget):
                item.update()
        if self.page == "settings":
            self.active.setStyleSheet(fields_style(theme))

    def set_private(self, enabled):
        self.private = enabled
        self.settings.setValue("privacyPref", enabled)

    def set_method(self, method):
        if method in METHODS and method != self.method:
            self.method = method
            self.settings.setValue("prefMethod", method)
            self.lab.close()
            self.archive = self.demo is not None
            self.shell.refresh()

    def library(self, page):
        if self.in_demo:
            self.leave_demo()
        self.navigate(page, library=True)

    def extra(self, page, *, sid=None, vehicle=None):
        self.target_car = vehicle
        self.target_sid = sid
        self.navigate(page, workspace=True)

    def navigate(self, page, *, workspace=False, library=False):
        if page == "assistant":
            page = "diag" if self.demo or self.selection.sid else "home"
            workspace = library = False
        if page not in PAGES:
            raise ValueError("Раздел не найден")
        self.stop()
        self.selection.new_request()
        self.details_only = False
        self.library_page = library
        if not workspace:
            self.target_sid = self.target_car = None
            if self.in_demo and page == "reports":
                self.target_sid = self.demo_report
            elif not self.in_demo and not library:
                self.target_sid = self.selection.sid
                self.target_car = self.selection.vehicle
        self.workspace = (
            page if not library and page in ("reports", "care", "fw", "tune") else None
        )
        self.page = page
        if page != "history":
            self.history_focus = None
        self.diagnosis = None
        if page == "diag" and not library:
            study = (
                Study.demo(self)
                if self.demo
                else None
                if self.in_demo
                else self.selection.study
            )
            if study:
                self.diagnosis = (study, "codes", study.result.blocks[0].address)
        if page != "care":
            self.care_example = None
        self.redraw()

    def open_session(self, sid):
        from .history_view import background
        from .study import load_selection

        ticket = self.selection.new_request()

        def ready(selection, error):
            if self.in_demo or ticket != self.selection.ticket:
                return
            if error or selection is None:
                self.notify(error or "Проверка недоступна.")
                return
            self.selection.choose(selection.study, selection.record)
            if selection.study:
                self.diagnose(selection.study)
            else:
                self.navigate("monitor" if selection.kind == "monitor" else "tune")

        background(self, lambda: load_selection(sid), ready)

    def open_file(self):
        from garage.usb_report import read_record
        from .history_view import background

        path = W.QFileDialog.getOpenFileName(
            self, "Открыть файл", "", "Запись OBD-II (*.json)"
        )[0]
        if not path:
            return
        ticket = self.selection.new_request()

        def ready(study, error):
            if ticket == self.selection.ticket and not self.in_demo:
                if error:
                    self.notify(error)
                else:
                    self.diagnose(study)

        def load():
            doc, text = read_record(Path(path))
            return Study.file(doc, "Запись из файла", text)

        background(self, load, ready)

    def load_latest(self):
        self.owner_reminders = []
        self.log_error = ""
        self.last = None
        self.loading = engine_log.DATABASE.is_file()
        if self.loading:
            read = ReadLatest(self.generation)
            read.result.ready.connect(self.received, C.Qt.QueuedConnection)
            C.QThreadPool.globalInstance().start(read)

    @C.Slot(int, object, str)
    def received(self, generation, record, error):
        if (
            generation != self.generation
            or self.page not in ("home", "diag")
            or self.in_demo
            or self.diagnosis
            or self.library_page
        ):
            return
        self.loading = False
        if isinstance(record, tuple):
            record, self.owner_reminders = record
        self.last, self.log_error = record, error
        self.redraw(preserve=True)

    def redraw(self, *, preserve=False):
        self.stop(not preserve)
        if not preserve:
            self.generation += 1
            self.loading = False
        self.shell.refresh()
        self.status.hide()
        area = self.scroll
        old_pos = area.verticalScrollBar().value()
        inner_pos = (
            self.active.chart_view.verticalScrollBar().value()
            if preserve and hasattr(self.active, "chart_view")
            else 0
        )
        focus = self.focusWidget()
        focus_key = (
            focus.objectName()
            if preserve and focus and area.isAncestorOf(focus)
            else ""
        )
        old = area.takeWidget()
        if old is not None:
            old.hide()
            old.deleteLater()
        home = self.page == "home"
        detail = self.page == "diag" and self.diagnosis is not None
        history = self.page == "history"
        area.setVerticalScrollBarPolicy(
            C.Qt.ScrollBarAlwaysOff
            if home or detail or history
            else C.Qt.ScrollBarAsNeeded
        )
        area.setHorizontalScrollBarPolicy(
            C.Qt.ScrollBarAlwaysOff
            if home or detail or history
            else C.Qt.ScrollBarAsNeeded
        )
        if (
            not self.expert
            and not self.library_page
            and (home or (detail and not self.details_only))
        ):
            from .owner import overview

            area.setVerticalScrollBarPolicy(C.Qt.ScrollBarAsNeeded)
            if home and not self.in_demo and not preserve:
                self.load_latest()
            content = self.active = overview(self)
        elif self.page == "settings":
            content = self.active = settings(self)
        elif self.page == "monitor" and self.demo:
            from .monitor import monitor

            content = self.active = monitor(self)
        elif (
            not self.in_demo
            and not self.library_page
            and not detail
            and self.page in ("diag", "monitor", "tune")
        ):
            from .first import owner_page

            if self.page == "diag" and not preserve:
                self.load_latest()
            content = self.active = owner_page(self)
        elif self.page in ("reports", "care", "fw", "tune") and (
            self.workspace == self.page or self.in_demo
        ):
            from .workspace import section

            content = self.active = section(self)
        elif history:
            content = self.active = History(self) if self.in_demo else Inspections(self)
        elif detail:
            content = self.active = Diagnosis(self)
        elif home:
            if not self.in_demo and not preserve:
                self.load_latest()
            content = self.active = Overview(self)
        else:
            title = label(
                ("" if self.in_demo else "Учебная библиотека · ") + PAGES[self.page][0],
                "title",
                True,
            )
            header = responsive(self, title, None, limit=655)
            if self.in_demo:
                self.active = Preview(self)
            else:
                self.active = LEGACY[self.page](self)
                if self.page in ("reports", "care", "fw", "tune"):
                    header.addWidget(
                        btn(
                            "Возможности" if self.page == "tune" else "Мой журнал",
                            lambda: self.navigate(self.page),
                            True,
                        )
                    )
                from .dialogs import select

                profile = select(
                    "libraryProfile", PROFILES, self.car.profile, "Учебный автомобиль"
                )
                profile.setFixedWidth(186)
                profile.currentIndexChanged.connect(
                    lambda: self.switch(profile.currentData())
                )
                header.addWidget(profile)
            body = column(header, (self.active, 1), gap=12)
            body.setContentsMargins(17, 12, 17, 12)
            content = widget(body, "base")
            content.setProperty("library", True)
        area.setWidget(content)
        if history:
            self.shell.refresh()
        area.verticalScrollBar().setValue(old_pos if preserve else 0)
        if inner_pos and hasattr(content, "chart_view"):
            content.chart_view.verticalScrollBar().setValue(inner_pos)
        if focus_key:
            item = content.findChild(W.QWidget, focus_key)
            if item:
                item.setFocus()

    def notify(self, text):
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def show_sheet(self, title, body, *actions):
        if self.sheet is None:
            self.sheet = Sheet(self, title, body, actions)
            self.sheet.open()

    def more(self):
        actions = [
            (
                k,
                PAGES[k][0],
                lambda page=k: self.navigate(page),
            )
            for k in tuple(PAGES)[4:]
            if self.expert or k in ("care", "settings")
        ]
        self.show_sheet(
            "Ещё", "Разделы Garage Lab", *actions, ("help", "Справка", self.help_page)
        )

    @property
    def in_demo(self):
        return self.previous is not None

    def help_page(self):
        if not self.sheet:
            help_page(self)

    def connection(self):
        if self.sheet or self.adapter:
            return
        if not self.in_demo:
            self.open_usb()
        elif self.lab.live:
            connected(self)
        else:
            self.wizard()

    def wizard(self):
        if self.sheet or self.adapter:
            return
        if not self.in_demo or self.demo or self.lab.live:
            self.disconnect_demo()
        e = self.lab.endpoint
        Wizard(self, Endpoint(self.method, e.port, e.baud, e.case))

    def scenarios(self):
        if self.in_demo:
            self.choose_demo()
        else:
            self.enter_demo("logan")

    def choose_demo(self):
        if not self.sheet and not self.adapter:
            cases(self)

    def start_demo(self):
        if not self.in_demo:
            self.stop()
            self.pre_demo_goal = (self.review_goal, self.review_symptom)
            self.return_details = None
            self.previous = (
                self.page,
                self.active,
                self.status.text(),
                self.status.isVisible(),
                self.diagnosis,
                self.library_page,
                self.workspace,
                self.target_sid,
                self.target_car,
            )
            self.selection.new_request()
            self.scroll = self.training
            self.stack.setCurrentWidget(self.scroll)

    def disconnect_demo(self):
        if self.adapter:
            return
        self.start_demo()
        self.lab.close()
        if self.lab.live is not None or self.lab.verified is not None:
            raise RuntimeError("Учебный канал не закрыт")
        self.demo = None
        self.config_profile = None
        self.archive = False
        self.navigate("home")

    def reset_demo(self):
        self.demo_reviews.clear()
        self.review_goal = "quick"
        self.lab.reset()
        for cache in (self.report_options,):
            for key in list(cache):
                if not isinstance(key, int):
                    del cache[key]
        self.history_facets.pop(True, None)
        self.history_page.pop(True, None)
        self.pairs = {k: v for k, v in self.pairs.items() if isinstance(k, int)}
        if self.in_demo:
            self.target_car = self.target_sid = None
        self.category = "Все"
        self.demo_report = None
        self.history_filter[True] = ("", "all")
        if self.in_demo:
            self.enter_demo("logan")
        else:
            self.notify("Начальные примеры демо восстановлены.")

    def enter_demo(self, profile):
        self.example({"logan": "log", "kalina": "ok"}[profile])

    def example(self, key):
        """Явный выбор готового результата без ожидания и без доступа к устройству."""
        if self.adapter or self.sheet:
            return
        self.start_demo()
        self.lab.select(Endpoint(method=self.method, case=key))
        if not self.lab.verify():
            failure(self, True)
            return
        sid = self.lab.finish(self.lab.begin(), self.private)
        if sid is None:
            failure(self, False)
            return
        self.show_result(sid)

    def show_result(self, sid, *, archive=False):
        if self.demo and self.demo.vehicle_id != self.lab.record(sid).vehicle_id:
            self.review_goal, self.review_symptom = "quick", ""
        self.target_car = self.target_sid = None
        self.demo_report = sid
        self.shop = False
        self.short_report = False
        self.config_profile = None
        self.demo = self.lab.record(sid)
        self.archive = archive or sid != self.lab.live
        self.demo_metric = 0
        self.navigate("home" if self.expert else "diag")
        if not archive and self.demo.binding == "fresh":
            identify(self)

    def leave_demo(self, page=None):
        if not self.in_demo:
            return
        if self.sheet:
            self.sheet.reject()
            if self.sheet:
                return
        self.stop()
        self.details_only = False
        self.lab.close()
        self.review_goal = "quick"
        self.review_symptom = ""
        self.return_details = None
        self.demo = None
        self.archive = False
        self.scroll = self.normal
        self.stack.setCurrentWidget(self.scroll)
        (
            self.page,
            self.active,
            status,
            visible,
            self.diagnosis,
            self.library_page,
            self.workspace,
            self.target_sid,
            self.target_car,
        ) = self.previous
        self.previous = None
        self.review_goal, self.review_symptom = self.pre_demo_goal
        old = self.training.takeWidget()
        old.deleteLater()
        if not page and (
            isinstance(self.active, Diagnosis) or getattr(self.active, "modern", False)
        ):
            self.redraw(preserve=True)
        elif page or self.page in ("home", "settings"):
            self.navigate(page or self.page)
        else:
            self.shell.refresh()
            self.notify(status if visible else "")

    def repeat(self):
        if self.sheet:
            return
        if self.demo and not self.archive and self.demo.session == self.lab.live:
            Wizard.consent(self)
        else:
            self.wizard()

    def open_metric(self, index):
        self.demo_metric = index
        self.navigate("monitor")

    def car_info(self):
        d = self.demo
        if not d.linked:
            if d.binding != "private":
                identify(self)
            return
        edit_card(self, self.lab.cards[d.vehicle_id])

    def diagnose(self, study, tab="codes", address=None):
        if self.in_demo != (study.origin == "demo"):
            return
        self.stop()
        if not self.diagnosis or self.diagnosis[0].session != study.session:
            self.details_only = False
        self.library_page = study.origin == "trip"
        if study.origin in ("file", "journal"):
            self.selection.choose(study, study.record)
            self.target_sid = self.selection.sid
            self.target_car = self.selection.vehicle
        self.page = "diag"
        self.diagnosis = (study, tab, address or study.result.blocks[0].address)
        self.redraw()

    def show_details(self, enabled):
        """Смена глубины одного результата не меняет предпочтение владельца."""
        self.details_only = enabled
        self.redraw()
        name = "backSimple" if enabled else "technical"
        button = self.active.findChild(W.QAbstractButton, name) if self.active else None
        if button:
            button.setFocus(C.Qt.FocusReason.TabFocusReason)

    def return_to_record(self):
        study = self.diagnosis[0]
        if study.origin == "trip":
            self.library("diag")
        else:
            self.navigate("history")
            if study.origin == "journal":
                self.active.refresh(study.session)
            else:
                self.active.show_detail()
                self.active.display(*study.original, study=study)

    def issue(self, a):
        issue_dialog(self, Study.demo(self), a)

    def systems(self):
        self.diagnose(Study.demo(self), "systems")

    def compare(self, address=None):
        compare(self, self.lab.check(self.demo.session), self.lab.catalog()[1], address)

    def reminder(self):
        if not self.sheet:
            from .workspace import reminders

            reminders(self)

    def job(self, key=None):
        from .care import job_details

        cards, records = self.lab.catalog()
        job_details(self, cards, records, self.lab.book, self.demo.vehicle_id, key)

    def open_demo_record(self, sid=None):
        self.show_result(sid or self.demo.session, archive=True)

    def return_live(self):
        if self.lab.live:
            self.show_result(self.lab.live)
        else:
            self.navigate("home")

    def open_record(self, record):
        if self.in_demo:
            return
        self.open_session(record.session)

    def about(self):
        self.stop()
        notices = ROOT / "NOTICE.txt"
        if not notices.is_file():
            notices = ROOT / "THIRD_PARTY_NOTICES.md"
        text = f"{APP_NAME} {__version__}  ·  Локальная диагностика и обслуживание\n\n"
        if notices.is_file():
            text += notices.read_text(encoding="utf-8")
        details(self, "О программе и лицензиях", text)

    def open_usb(self):
        self.stop()
        if self.in_demo or self.sheet or self.adapter is not None:
            return
        self.selection.new_request()
        dlg = Adapter(self)
        self.adapter = dlg
        dlg.finished.connect(self.finished_usb)
        dlg.open()

    def finished_usb(self, _):
        dlg = self.adapter
        self.adapter = None
        dlg.deleteLater()
        self.selection.stage = "idle"
        if self.deferred_mode is not None:
            value, self.deferred_mode = self.deferred_mode, None
            self.set_mode(value)
        if self.closing_usb and self.selection.link != "uncertain":
            self.closing_usb = False
            C.QTimer.singleShot(0, self.close)
            return
        self.closing_usb = False
        if (
            dlg.completed is not None
            and dlg.ticket == self.selection.ticket
            and not self.in_demo
        ):
            self.open_session(dlg.completed)
        elif dlg.attempted and dlg.ticket == self.selection.ticket and not self.in_demo:
            self.navigate("diag")
            self.notify(dlg.result.toPlainText().splitlines()[0])

    def closeEvent(self, event):
        if self.sheet:
            self.sheet.reject()
            if self.sheet:
                event.ignore()
                return
        self.lab.close()
        if self.adapter is not None:
            self.closing_usb = self.adapter.busy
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
                "Закрытие Garage Lab",
                "Не удалось сохранить позицию. Закрыть программу без сохранения позиции?",
            ):
                event.ignore()
                return
        if not self.isMaximized():
            self.settings.setValue("windowSize", self.size())
        self.settings.sync()
        self.selection.new_request()
        self.generation += 1
        W.QApplication.instance().removeEventFilter(self)
        event.accept()


def run(path, *, inspections=False):
    if not W.QApplication.instance() and "QT_SCALE_FACTOR" not in os.environ:
        prefs = C.QSettings(
            str(Path(path).with_name("display.ini")), C.QSettings.IniFormat
        )
        scale = str(prefs.value("uiScale", "100"))
        if scale in ("110", "125", "150"):
            os.environ["QT_SCALE_FACTOR"] = str(int(scale) / 100)
    app = W.QApplication.instance() or W.QApplication(sys.argv[:1])
    register_fonts()
    app.setStyle("Fusion")
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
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
                APP_NAME,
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
