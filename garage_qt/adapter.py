"""Явный выбор, разовые согласия и ожидание закрытия порта вне потока окна."""

from dataclasses import replace
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread

from PySide6 import QtCore as C
from PySide6 import QtWidgets as W

from garage import (
    PROFILES,
    adapter_check,
    adapter_report,
    adapter_store,
    identity,
    series,
)
from garage.engine import (
    Session,
    read_basic,
    read_monitor,
    read_supported,
    read_vehicle,
)
from garage.engine_log import last_session
from garage.transports import discover
from garage.usb import BAUDS, CloseError, UsbError, check_adapter
from garage.usb_report import export_last

from . import connection_help as guide
from .design import (
    CheckBox,
    arrange,
    btn,
    card,
    column,
    combo,
    confirm,
    label,
    row,
    text_area,
)
from .dialogs import Dialog, frame, notice, pairs, paragraph, select, symbol
from .overview_data import number
from .simulation import ALL_CASES as CASES, METHODS, PORTS, RATES
from .widgets import Button, Ink


def _work(queue, task):
    try:
        queue.put((True, task()))
    except UsbError as exc:
        queue.put((False, exc))
    except Exception:
        queue.put(
            (
                False,
                UsbError(
                    "Операция прервана. Проверьте подключение и доступ к локальным файлам."
                ),
            )
        )


class Adapter(W.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        if parent.testAttribute(C.Qt.WA_DontShowOnScreen):
            self.setAttribute(C.Qt.WA_DontShowOnScreen)
        self.setWindowTitle("Garage Lab · USB ELM327")
        screen = self.screen().availableGeometry()
        self.resize(
            min(830, parent.width(), screen.width() - 30),
            min(610, parent.height(), screen.height() - 60),
        )
        self.owner_mode = not parent.expert
        self.last_check = None
        self.check_source = (
            "model" if getattr(parent, "adapter_model", False) else "usb"
        )
        self.card_button = btn("Мой адаптер", self.show_card)
        self.card_button.setObjectName("myAdapter")
        self.prior_ports = None
        self.scanned = False
        self.auto_rate = False
        self.context = parent.selection
        self.ticket = self.context.ticket
        self.context.stage = "choose"
        self.completed = None
        self.attempted = False
        self.updates = SimpleQueue()
        self.ports = ()
        self.verified = None
        self.busy = False
        self.pending_close = False
        self.cancel = None
        self.out = SimpleQueue()
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.finish)
        self.port = combo([], -1, "Выберите порт")
        self.baud = combo(BAUDS, -1, "Скорость, бит/с")
        self.profile = combo(PROFILES.values(), -1, "Ручная подпись")
        self.port.setAccessibleName("Порт USB ELM327")
        self.baud.setAccessibleName("Скорость USB, бит/с")
        self.profile.setAccessibleName("Модель для ручной подписи")
        self.remember = CheckBox("Узнать автомобиль по VIN")
        self.remember.setToolTip(
            "Только при согласии. Сохраняются сведения паспорта и локальный признак без самого VIN."
        )
        if parent.private:
            self.remember.hide()
        self.remember.setEnabled(not parent.private)
        self.old = CheckBox("Журнал с ручным выбором машины")
        self.old.toggled.connect(self.legacy)
        self.profile.hide()
        self.port.currentIndexChanged.connect(self.changed)
        self.port.currentIndexChanged.connect(lambda: guide.suggest(self))
        self.baud.currentIndexChanged.connect(self.changed)
        self.profile.currentIndexChanged.connect(self.controls)
        self.scan_button = btn("Найти адаптер", self.scan, self.owner_mode)
        self.probe_button = btn("Проверить адаптер", self.probe, True)
        self.maps = btn("Список параметров", self.poll)
        self.basic = btn("Считать данные", lambda: self.poll(basic=True), True)
        self.bookmark = btn("Заметил проблему", self.mark)
        self.recording = self.live_panel = None
        self.capture = btn("Запись 60 с", self.record)
        self.duration = W.QSpinBox()
        self.duration.setObjectName("seconds")
        self.duration.setAccessibleName("Длительность записи, секунды")
        self.duration.setRange(1, 600)
        self.duration.setValue(60)
        self.duration.setSuffix(" с")
        self.duration.setMinimumWidth(94)
        self.duration.valueChanged.connect(
            lambda n: self.capture.setText(f"Запись {n} с")
        )
        self.tests = CheckBox("Лампа и самотесты · 0101")
        if self.owner_mode:
            self.tests.setText("Проверить индикатор двигателя и самотесты")
        self.tests.setToolTip(
            "Один раз при чтении или записи, если блок заявил поддержку."
        )
        self.sensors = btn("Датчики · 8")
        self.sensors.setCheckable(True)
        self.options = W.QWidget()
        grid = W.QGridLayout(self.options)
        grid.setContentsMargins(0, 4, 0, 6)
        self.params = {}
        for i, pid in enumerate(series.PIDS[:-1]):
            control = CheckBox(f"{pid:02X} · {series.NAMES[i]}")
            control.setObjectName(f"pid{pid:02X}")
            control.setChecked(pid in series.DEFAULT)
            control.toggled.connect(self.sensor_count)
            self.params[pid] = control
            grid.addWidget(control, i // 2, i % 2)
        self.sensors.toggled.connect(self.options.setVisible)
        self.options.hide()
        self.history = btn("Последний сеанс", self.last)
        self.export = btn("Сохранить отчёт", self.save)
        self.retry = btn("Повторить", self.retry_step)
        self.modify = btn("Изменить подключение", self.scan)
        self.retry.hide()
        self.modify.hide()
        self.note = label("", "muted", True)
        self.progress = W.QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(6)
        self.progress.setAccessibleName("Выполняется проверка")
        self.progress.hide()
        self.partial_button = btn("Открыть полученные данные", self.complete)
        self.partial_button.hide()
        self.result = text_area(104)
        self.result.setMaximumHeight(122)
        self.result.setAccessibleName("Результат проверки USB")
        self.result.setPlainText(
            "Порты не запрашивались. Для просмотра результатов откройте «История»."
        )
        self.failure_entry = None
        from garage.diagnostic_log import LABEL

        self.log_button = btn(LABEL, self.share_failure)
        self.log_button.setObjectName("aiLog")
        self.log_button.hide()
        self.manual = btn("Настроить вручную")
        self.manual.setCheckable(True)
        self.manual.setChecked(not self.owner_mode)
        self.manual.toggled.connect(self.adjust)
        self.manual.setVisible(self.owner_mode)
        self.preset = select(
            "observation", {k: k for k in guide.SETS}, "Общий набор", "Набор наблюдений"
        )
        self.preset.currentIndexChanged.connect(self.choose_set)
        self.record_hint = label("", "muted", True)
        self.choose_set()
        self.stop_button = btn("Отменить", self.stop)
        self.close_button = btn("Закрыть", self.reject)
        frame = W.QVBoxLayout(self)
        scroll = W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.NoFrame)
        pane = W.QWidget()
        lay = W.QVBoxLayout(pane)
        lay.setContentsMargins(2, 2, 2, 2)
        self.lines = []

        def line(*items):
            layout = row(*items)
            self.lines.append(layout)
            return layout

        self.steps = label(
            "1   Подключить адаптер       2   Считать данные       3   Посмотреть результат",
            "heading",
            True,
        )
        self.steps.setVisible(self.owner_mode)
        self.step_hint = label(
            "Если автомобиль поддерживает, эта опция покажет состояние лампы и готовность самопроверок. Без неё эти данные останутся неизвестными.",
            "muted",
            True,
        )
        if parent.review_symptom == "lamp":
            self.step_hint.setText("Горит Check Engine? " + self.step_hint.text())
            self.step_hint.setStyleSheet("color:" + parent.theme.amber)
        self.step_hint.setVisible(self.owner_mode)
        self.speed_hint = label("", "muted", True)
        self.speed_hint.hide()
        self.more_sensors = btn("Записать показания датчиков")
        self.more_sensors.setCheckable(True)
        self.more_sensors.setChecked(not self.owner_mode or parent.page == "monitor")
        self.more_sensors.setVisible(self.owner_mode)
        self.more_sensors.toggled.connect(self.adjust)
        self.duration_title = label("Длительность")
        self.available_hint = label(
            "В запись попадут только заявленные датчики каждого блока. Лампа и самотесты читаются один раз, если отмечены.",
            "muted",
            True,
        )
        self.read_step = card(
            label(
                "Что проверить" if self.owner_mode else "2    Чтение с автомобиля",
                "heading",
                True,
            ),
            label(
                "Разовая проверка · обороты, температура, скорость, три группы кодов и стоп-кадр № 0. Список параметров и запись от 1 до 600 секунд запускаются отдельно.",
                "muted",
                True,
            ),
            self.step_hint,
            line(self.remember, self.tests, None, self.basic),
            label(
                "Приватный режим. VIN не запрашивается. Измерения останутся в журнале."
                if parent.private
                else "Измерения сохраняются в журнале. При распознавании сохраняются паспорт и локальный признак без самого VIN.",
                "muted",
                True,
            ),
            self.more_sensors,
            self.preset,
            self.record_hint,
            line(
                self.maps,
                None,
                self.sensors,
                self.duration_title,
                self.duration,
                self.capture,
            ),
            self.options,
            self.available_hint,
        )
        arrange(
            lay,
            line((self.steps, 1), None, self.card_button),
            card(
                label(
                    "Выберите USB-адаптер"
                    if self.owner_mode
                    else "1    Проверка адаптера",
                    "heading",
                ),
                self.manual,
                self.speed_hint,
                line(
                    self.scan_button, (self.port, 1), (self.baud, 1), self.probe_button
                ),
                label(
                    "Подключите USB-адаптер. Поиск не открывает порты. Некоторым адаптерам нужно питание от разъёма автомобиля."
                    if self.owner_mode
                    else "Сверьте порт и скорость по инструкции. Проверка отправляет только ATI и закрывает порт.",
                    "muted",
                    True,
                ),
            ),
            self.read_step,
            self.note,
            line(self.old, (self.profile, 1), None, self.history, self.export),
            self.progress,
            (self.result, 1),
            self.partial_button,
            self.log_button,
            line(self.modify, self.retry),
        )
        scroll.setWidget(pane)
        self.setup_scroll = scroll
        frame.addWidget(scroll, 1)
        frame.addLayout(line(self.bookmark, None, self.stop_button, self.close_button))
        self.legacy(False)
        self.adjust()
        if self.owner_mode:
            self.old.hide()
        for b in self.findChildren(W.QPushButton):
            b.setAutoDefault(False)
        self.scan_button.setFocus()

    def keyPressEvent(self, event):
        if event.key() in (C.Qt.Key_Return, C.Qt.Key_Enter):
            control = self.focusWidget()
            if isinstance(control, W.QPushButton) and not event.isAutoRepeat():
                control.click()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for layout in getattr(self, "lines", ()):
            limit = 465 if layout is self.lines[-1] else 770
            layout.setDirection(
                W.QBoxLayout.TopToBottom
                if self.width() < limit
                else W.QBoxLayout.LeftToRight
            )

    def legacy(self, shown):
        if not shown:
            self.profile.setCurrentIndex(-1)
        for item in (self.profile, self.history, self.export):
            item.setVisible(shown)
        self.remember.setChecked(False)
        self.controls()

    def selection(self):
        i, j = self.port.currentIndex(), self.baud.currentIndex()
        if 0 <= i < len(self.ports) and 0 <= j < len(BAUDS):
            return self.ports[i], BAUDS[j]

    def adjust(self):
        manual = self.manual.isChecked() or not self.owner_mode
        self.port.setVisible(manual)
        self.probe_button.setVisible(bool(self.ports) or manual)
        self.baud.setVisible(manual)
        self.maps.setVisible(manual)
        show = self.more_sensors.isChecked()
        for w in (self.preset, self.record_hint, self.capture, self.available_hint):
            w.setVisible(show)
        for w in (self.duration, self.duration_title, self.sensors):
            w.setVisible(manual and show)
        self.options.setVisible(manual and show and self.sensors.isChecked())

    def choose_set(self):
        choices = guide.SETS[self.preset.currentText()]
        for pid, field in self.params.items():
            field.setChecked(pid in choices)
        self.record_hint.setText(
            " · ".join(series.NAMES[series.PIDS.index(pid)] for pid in choices)
            + ". Доступность проверяется перед записью. Графики откроются после сохранения."
        )

    def share_failure(self):
        if self.busy or self.failure_entry is None:
            return
        from .log_preview import open_log

        self.hide()
        dlg = open_log(self.parent(), entry=self.failure_entry)
        dlg.finished.connect(self.show)

    def sensor_count(self):
        self.sensors.setText(
            "Датчики · " + str(sum(c.isChecked() for c in self.params.values()))
        )

    def controls(self):
        self.card_button.setEnabled(not self.busy)
        # Одно главное действие после отказа при обращении к автомобилю.
        help_needed = bool(
            self.owner_mode
            and not self.busy
            and self.last_check
            and self.last_check.issue
            and self.last_check.event("0100")
            and self.context.link != "uncertain"
        )
        self.card_button.setObjectName("primary" if help_needed else "myAdapter")
        self.card_button.style().polish(self.card_button)
        free = not self.busy and self.context.link != "uncertain"
        for field in (self.baud, self.scan_button, self.profile):
            field.setEnabled(free)
        self.bookmark.setVisible(self.busy and self.recording is not None)
        self.stop_button.setVisible(self.busy and self.cancel is not None)
        self.stop_button.setEnabled(self.busy and self.cancel is not None)
        self.port.setEnabled(free and bool(self.ports))
        self.probe_button.setEnabled(free and self.selection() is not None)
        self.old.setEnabled(free)
        self.probe_button.setObjectName(
            "" if self.verified or help_needed else "primary"
        )
        self.probe_button.style().polish(self.probe_button)
        self.manual.setVisible(self.owner_mode and not help_needed)
        self.remember.setEnabled(
            free and not self.old.isChecked() and not self.parent().private
        )
        chosen = free and self.profile.currentIndex() >= 0
        for field in (self.history, self.export):
            field.setEnabled(chosen)
        for control in (self.sensors, self.options, self.duration, self.tests):
            control.setEnabled(free and not self.old.isChecked())
        if self.old.isChecked():
            self.tests.setChecked(False)
        self.capture.setEnabled(
            free and self.verified is not None and not self.old.isChecked()
        )
        for field in (self.maps, self.basic):
            field.setEnabled(
                free
                and (not self.old.isChecked() or chosen)
                and self.verified is not None
            )
        if not free:
            note = "Операция выполняется. Дождитесь результата."
        elif self.verified and self.old.isChecked() and not chosen:
            note = "Адаптер проверен. Выберите машину для ручной подписи или отключите этот режим."
        elif self.verified:
            note = "Адаптер ответил. Автомобиль ещё не проверен. Порт закрыт."
        elif self.selection():
            note = "Windows видит устройство. Связь пока не проверена. Проверьте адаптер перед чтением."
        elif self.ports:
            note = "Windows видит устройство. Связь пока не проверена. Выберите порт и скорость по инструкции к адаптеру."
        else:
            note = (
                "Повторите поиск после подключения адаптера."
                if self.scanned
                else "Подключите USB-адаптер и нажмите «Найти адаптер». Поиск не открывает порт."
            )
        if self.last_check and not self.busy and self.last_check.issue:
            note = (
                "Опрос остановлен. Новая проверка потребует подтверждения."
                if self.owner_mode
                else adapter_report.owner(self.last_check)
            )
        elif (
            self.last_check
            and not self.busy
            and self.last_check.mode == "info"
            and not self.verified
        ):
            note = (
                "Сведения запрошены. Для чтения автомобиля нажмите «Проверить адаптер»."
            )
        if self.check_source == "model":
            note = adapter_check.SOURCE["model"] + " · " + note
        if self.context.link == "uncertain":
            note = "Закрытие порта не подтверждено. Прекратите проверку и закройте Garage Lab."
        self.note.setText(note)
        if self.owner_mode:
            self.scan_button.setObjectName(
                "" if self.selection() or self.verified else "primary"
            )
            self.scan_button.style().polish(self.scan_button)
            self.probe_button.setVisible(bool(self.ports) or self.manual.isChecked())
            self.read_step.setVisible(
                self.verified is not None
                or self.busy
                and self.kind not in ("scan", "probe", "info")
            )
            self.scan_button.setText(
                "Повторить поиск"
                if self.scanned and not self.ports
                else "Найти адаптер"
            )
        self.more_sensors.setEnabled(free)
        self.manual.setEnabled(free)
        self.preset.setEnabled(free and not self.old.isChecked())

    def retry_step(self):
        if self.selection():
            self.probe()
        else:
            self.scan()

    def changed(self):
        self.last_check = None
        self.card_button.setText("Мой адаптер")
        if not self.busy:
            self.steps.setText("1   Подключить адаптер")
        self.failure_entry = None
        self.partial_button.hide()
        self.log_button.hide()
        if self.sender() is self.baud:
            self.auto_rate = False
        if (
            self.owner_mode
            and self.scanned
            and not self.busy
            and self.speed_hint.isVisible()
        ):
            self.speed_hint.setText(
                "Сверьте порт и скорость перед проверкой."
                if self.selection()
                else "Выберите порт и скорость по инструкции."
            )
        self.verified = None
        self.remember.setChecked(False)
        if not self.busy:
            self.context.stage = "choose"
            self.result.setPlainText("Подтвердите текущий выбор порта и скорости.")
        self.controls()

    def scan(self):
        if self.busy:
            return
        self.verified = None
        self.last_check = None
        self.prior_ports = self.ports if self.scanned else None
        self.ports = ()
        self.port.clear()
        self.baud.setCurrentIndex(-1)
        self.start(
            "scan",
            lambda: discover("usb"),
            "Ищем подключённый адаптер · без открытия портов…",
        )

    def probe(self):
        selection = self.selection()
        if self.busy or not selection:
            return
        self.changed()
        port, baud = selection
        if not confirm(
            self,
            "Проверить связь с выбранным USB-адаптером? Данные автомобиля пока не запрашиваются.",
            f"{port.name} · {baud} бит/с\n\nЭто порт USB ELM327? Открыть его, один раз запросить версию командой ATI и закрыть?",
        ):
            return
        cancel = Event()
        self.probing = selection
        self.start(
            "probe",
            lambda: check_adapter(port, baud, confirmed=True, cancel=cancel),
            "Проверяем ответ адаптера…",
            cancel,
        )

    def show_card(self):
        if not self.busy:
            from .adapter_card import AdapterCard

            AdapterCard(self.parent(), self)

    def inspect(self):
        selection = self.selection()
        if self.busy or not selection or self.context.link == "uncertain":
            return
        from garage.usb import inspect_adapter

        port, baud = selection
        if not confirm(
            self,
            "Проверить сведения адаптера?",
            f"{port.name} · {baud} бит/с\n\nATI → ATRV → ATDPN\nВерсия, оценка напряжения на входе и текущая настройка протокола. Затем порт закроется. Запросов автомобилю не будет.",
        ):
            return
        if self.selection() != selection:
            return
        cancel = Event()
        self.start(
            "info",
            lambda: inspect_adapter(port, baud, confirmed=True, cancel=cancel),
            "Проверяем сведения адаптера…",
            cancel,
        )

    def mark(self):
        if self.recording is not None:
            ok = self.recording.mark()
            self.note.setText(
                "Момент отмечен. Доступные точки до и после сохранятся в истории."
                if ok
                else "Сейчас нельзя поставить метку. Дождитесь начала записи показаний."
            )

            self.live_panel.notice.setText(self.note.text())
            self.live_panel.notice.setVisible(not ok)
            if ok:
                self.live_panel.update_points(*self.recording.snapshot())

    def record(self):
        if (
            self.busy
            or not self.verified
            or self.selection() != self.verified
            or self.old.isChecked()
        ):
            return
        port, baud = self.verified
        duration = self.duration.value()
        requested = tuple(
            pid for pid, field in self.params.items() if field.isChecked()
        )
        if not requested:
            self.result.setPlainText(
                "Выберите хотя бы один датчик. Для одних самотестов отметьте их и нажмите «Считать данные»."
            )
            self.sensors.setChecked(True)
            return
        names = ", ".join(series.NAMES[series.PIDS.index(pid)] for pid in requested)
        if self.tests.isChecked():
            requested += (1,)
            names += ". Однократно — лампа и самотесты (0101)"
        if not confirm(
            self,
            f"Разрешить мониторинг до {duration} с?",
            f"{port.name} · {baud} бит/с. Машина стоит, стояночный тормоз включён, есть согласие владельца? После проверки карт поддержки будут запрошены только заявленные параметры.\n\n{names}.\n\nБез VIN. Для остановки нажмите «Остановить». Запись сохранится в истории.",
        ):
            return
        cancel = Event()
        self.verified = None
        from garage.series import Capture

        self.tests.setChecked(False)
        self.sensors.setChecked(False)
        from .dashboard import Panel

        if self.live_panel is not None:
            self.layout().removeWidget(self.live_panel)
            self.live_panel.deleteLater()
        self.live_panel = Panel(self.parent(), live=True)
        self.layout().insertWidget(0, self.live_panel, 1)
        self.setup_scroll.hide()
        self.bookmark.setEnabled(True)
        self.recording = Capture()
        self.stop_button.setText("Остановить")
        self.start(
            "read",
            lambda: read_monitor(
                port,
                baud,
                confirmed=True,
                vehicle_confirmed=True,
                monitor_confirmed=True,
                parameters=requested,
                duration=duration,
                progress=self.updates.put,
                keep_partial=True,
                cancel=cancel,
                capture=self.recording,
            ),
            "Проверяем карты датчиков перед записью…",
            cancel,
        )

    def poll(self, *, basic=False):
        i = self.profile.currentIndex()
        if (
            self.busy
            or (self.old.isChecked() and i < 0)
            or not self.verified
            or self.selection() != self.verified
        ):
            return
        port, baud = self.verified
        key = tuple(PROFILES)[i] if i >= 0 else None
        vin = (
            basic
            and key is None
            and self.remember.isChecked()
            and not self.parent().private
        )
        name = PROFILES.get(key, "Без выбора машины")
        plan = (
            "список 0100, доступные обороты, температуру, скорость, коды 03, 07, 0A и стоп-кадр № 0 (режим 02)"
            if basic
            else "только список 0100 и заявленные продолжения, до восьми карт поддержки"
        )
        tests = basic and key is None and self.tests.isChecked()
        if tests:
            plan += ", лампу и самотесты (0101) при заявленной поддержке"
        if vin and not confirm(
            self,
            "Узнать автомобиль по VIN?",
            "Распознавание добровольное. Без VIN доступны обычные показания и коды. Разрешить отдельные запросы распознавания?",
        ):
            self.remember.setChecked(False)
            vin = False
        if vin:
            plan += ", поддержку VIN (0900) и при наличии VIN (0902) для локального распознавания"
        if not confirm(
            self,
            "Разрешить обращение к автомобилю?",
            f"{name} · {port.name} · {baud} бит/с\n\nМашина стоит, стояночный тормоз включён, владелец согласен?\n\n"
            f"Garage Lab повторно проверит адаптер, вернёт его рабочие параметры к стандартным, включит поиск протокола OBD-II и один раз запросит {plan}. "
            "Сеанс сохранится в журнале USB. Разрешить чтение?",
        ):
            self.result.setPlainText(
                "Чтение отменено. Запросы к машине не отправлялись."
            )
            return
        self.verified = None
        self.profile.setCurrentIndex(-1)
        self.remember.setChecked(False)
        self.tests.setChecked(False)
        cancel = Event()
        read = read_basic if basic else read_supported
        extra = {"basic_confirmed": True, "keep_partial": True} if basic else {}
        self.start(
            "read",
            (
                lambda: read_vehicle(
                    port,
                    baud,
                    confirmed=True,
                    vehicle_confirmed=True,
                    basic_confirmed=True,
                    remember=vin,
                    self_tests=tests,
                    keep_partial=True,
                    progress=self.updates.put,
                    cancel=cancel,
                )
            )
            if basic and key is None
            else lambda: read(
                port,
                baud,
                key,
                confirmed=True,
                vehicle_confirmed=True,
                cancel=cancel,
                return_session=True,
                progress=self.updates.put,
                **extra,
            ),
            f"{name} · {port.name} · Идёт чтение…",
            cancel,
        )

    def last(self):
        i = self.profile.currentIndex()
        if not self.busy and i >= 0:
            self.start(
                "history",
                lambda: last_session(tuple(PROFILES)[i]),
                "Открываем журнал USB…",
            )

    def save(self):
        i = self.profile.currentIndex()
        if self.busy or i < 0:
            return
        key = tuple(PROFILES)[i]
        folder = W.QFileDialog.getExistingDirectory(
            self, PROFILES[key] + " · Папка для отчёта"
        )
        if folder:
            self.start(
                "export", lambda: export_last(key, Path(folder)), "Сохраняем отчёт…"
            )

    def start(self, kind, task, caption, cancel=None):
        if self.busy:
            return
        self.progress.show()
        self.partial_button.hide()
        self.stop_button.setText("Остановить")
        self.retry.hide()
        self.modify.hide()
        self.failure_entry = None
        self.log_button.hide()
        if kind == "read":
            self.attempted = True
            self.context.choose()
            self.context.attempted = True
            self.ticket = self.context.ticket
        self.context.stage = kind
        if kind in ("read", "probe", "info"):
            self.context.link = "pending"
            check = self.last_check = adapter_check.Check(
                "basic" if kind == "read" else kind,
                self.selection()[1],
                self.check_source,
            )
            operation = task

            def task():
                return adapter_store.record(check, operation)

        self.kind = kind
        self.busy = True
        self.cancel = cancel
        self.controls()
        self.result.setPlainText(caption)
        if kind == "read":
            self.steps.setText("2   Ждём ответ автомобиля")
        if kind == "probe":
            self.steps.setText("1   Проверяем адаптер")
        if kind in ("read", "probe"):
            self.setup_scroll.ensureWidgetVisible(self.result)
        try:
            Thread(target=_work, args=(self.out, task), daemon=False).start()
        except RuntimeError:
            self.out.put((False, UsbError("Не удалось запустить операцию.")))
        self.timer.start(30)
        if self.recording is not None:
            self.stop_button.setFocus()

    def finish(self):
        if self.recording is not None and self.live_panel.ready():
            self.live_panel.update_points(*self.recording.snapshot())
        while not self.updates.empty():
            line = self.updates.get_nowait()
            if self.cancel and not self.cancel.is_set():
                self.result.setPlainText(line)
                if self.kind == "read":
                    if "закрываем порт" in line:
                        self.steps.setText("3   Сохраняем результат")
                    elif "Читаем" in line or "Запись" in line:
                        self.steps.setText("2   Считываем данные")
        try:
            ok, result = self.out.get_nowait()
        except Empty:
            return
        self.timer.stop()
        self.progress.hide()
        self.stop_button.setText("Отменить")
        if self.recording is not None:
            self.live_panel.update_points(*self.recording.snapshot())
            self.live_panel.hide()
            self.setup_scroll.show()
        self.recording = None
        self.busy = False
        cancelled = self.cancel and self.cancel.is_set()
        self.cancel = None
        if self.kind in ("probe", "read", "info"):
            self.context.link = (
                "uncertain" if isinstance(result, CloseError) else "closed"
            )
        stale = self.ticket != self.context.ticket
        self.context.stage = "choose"
        if stale:
            self.pending_close = True
        if (
            ok
            and isinstance(result, Session)
            and result.duration
            and result.trace
            and not self.pending_close
            and not stale
        ):
            self.session = result
            self.complete()
            return
        if cancelled or self.pending_close or stale:
            self.verified = None
            if not isinstance(result, CloseError):
                has_data = (
                    isinstance(result, Session)
                    and result.snapshot
                    and result.snapshot.results
                )
                if has_data:
                    self.session = result
                    self.partial_button.show()
                self.steps.setText("Проверка остановлена")
                result = "Проверка остановлена. " + (
                    "Полученные ответы сохранены отдельно в истории."
                    if has_data
                    else "Активного подключения нет."
                )
        elif ok and self.kind == "scan":
            self.scanned = True
            result = guide.found(self, result)
            if not self.ports:
                self.steps.setText("Не удалось подключиться к адаптеру")
                self.failure_entry = guide.discovery("absent")
                self.log_button.show()
                self.scan_button.setFocus()
            else:
                self.steps.setText("Выберите адаптер и скорость")
            self.speed_hint.setText(result)
            self.speed_hint.setVisible(self.owner_mode and bool(self.ports))
            if self.owner_mode:
                self.manual.setChecked(
                    bool(self.ports) and (len(self.ports) != 1 or not self.selection())
                )
                if self.selection():
                    self.speed_hint.setText(
                        self.port.currentText()
                        + " · "
                        + self.baud.currentText()
                        + " бит/с. "
                        + result
                    )
        elif ok and self.kind == "info":
            result = "\n".join(
                [
                    adapter_report.owner(self.last_check),
                    "Порт закрыт.",
                    *adapter_report.evidence(self.last_check),
                    *adapter_report.events(self.last_check),
                ]
            )
            self.steps.setText("Сведения адаптера · порт закрыт")
        elif ok and self.kind == "probe" and self.probing == self.selection():
            self.verified = self.probing
            guide.remember(self)
            self.steps.setText("2   Считать данные · адаптер ответил")
            self.context.stage = "consent"
            self.read_step.show()
            self.setup_scroll.ensureWidgetVisible(self.basic)
        elif ok and isinstance(result, Session):
            self.session = result
            match = result.match
            if (
                result.status in ("ok", "partial")
                and match
                and match.token
                and not match.vehicle
            ):
                self.start(
                    "cards",
                    self.available_cards,
                    "Проверка сохранена. Открываем список карточек…",
                )
                return
            self.complete()
            return
        elif ok and self.kind == "cards":
            self.offer(result)
            return
        elif ok and self.kind == "bind":
            self.complete()
            return
        elif not ok and self.kind in ("cards", "bind"):
            W.QMessageBox.warning(self, "Проверка сохранена без привязки", str(result))
            self.complete()
            return
        elif not ok:
            self.failure_entry = (
                guide.discovery("driver")
                if self.kind == "scan"
                else guide.attempt(result)
            )
            if self.last_check and self.kind in ("probe", "read", "info"):
                if self.last_check.issue in (
                    "changed",
                    "driver",
                    "busy",
                    "open",
                    "occupied",
                    "access",
                    "speed",
                    "close",
                    "lock",
                    "transport",
                ):
                    self.verified = None
                self.failure_entry = (
                    replace(self.failure_entry, adapter=self.last_check)
                    if self.failure_entry
                    else adapter_store.entry(self.last_check)
                )
            self.log_button.setVisible(self.failure_entry is not None)
            self.steps.setText("Проверка не завершена")
            if self.owner_mode and not isinstance(result, CloseError):
                result = (
                    adapter_report.owner(self.last_check)
                    if self.last_check
                    else guide.failure(result)
                )
            if (
                self.owner_mode
                and not isinstance(result, CloseError)
                and self.kind in ("probe", "read", "scan", "info")
            ):
                check = self.last_check
                if check and check.event("0100") and check.event("0100").status != "ok":
                    self.steps.setText(
                        "Адаптер работает. Ответ автомобиля не подтверждён"
                    )
                    result = (
                        "Адаптер ответил. Автомобиль не ответил на первый запрос или ответ не удалось разобрать. "
                        + adapter_check.ISSUES.get(
                            check.issue, "Проверьте ответ в журнале"
                        )
                        + "."
                        + "\nПроверьте питание и требования руководства автомобиля. Уточните совместимость протокола. Положение HS/MS проверяйте только после отключения."
                    )
                elif (
                    not check
                    or not check.event("ATI")
                    or check.event("ATI").status != "ok"
                ):
                    self.steps.setText("Не удалось подключиться к адаптеру")
                elif not check.event("0100") and self.kind == "read":
                    self.steps.setText("Настройка адаптера не завершена")
            if not isinstance(result, CloseError):
                self.retry.setText(
                    "Повторить поиск"
                    if self.kind == "scan"
                    else "Повторить проверку адаптера"
                )
                self.retry.show()
                self.modify.show()
        if self.last_check and self.kind in ("probe", "info", "read"):
            if not getattr(self.last_check, "saved", False) and not isinstance(
                result, CloseError
            ):
                result = str(result) + "\nНе удалось сохранить снимок адаптера."
            if ok and self.kind in ("probe", "info") and not cancelled:
                self.failure_entry = adapter_store.entry(self.last_check)
                self.log_button.show()
            if cancelled and not isinstance(result, CloseError):
                self.failure_entry = adapter_store.entry(self.last_check)
                self.log_button.show()
            self.card_button.setText(
                "Что проверить"
                if self.last_check.issue and self.last_check.event("0100")
                else "Мой адаптер · Подробнее"
            )
        self.result.setPlainText(str(result))
        self.controls()
        if (
            not ok
            and self.owner_mode
            and self.last_check
            and self.last_check.event("0100")
        ):
            self.card_button.setFocus()
        if self.kind == "info":
            self.setup_scroll.ensureWidgetVisible(self.result)
        elif self.verified:
            self.basic.setFocus()
        if not ok:
            self.setup_scroll.ensureWidgetVisible(self.result)
        if isinstance(result, CloseError):
            for item in (self.probe_button, self.scan_button, self.port, self.baud):
                item.setEnabled(False)
            self.note.setText("Закрытие порта не подтверждено. Прекратите проверку.")
        if self.pending_close:
            self.pending_close = False
            if isinstance(result, CloseError):
                W.QMessageBox.warning(self, "Проверьте адаптер", str(result))
            else:
                self.reject()

    def complete(self):
        self.controls()
        self.completed = self.session.session_id
        if self.last_check and not getattr(self.last_check, "saved", False):
            self.parent().notify(
                "Сеанс сохранён. Не удалось сохранить снимок адаптера."
            )
        self.result.setPlainText(f"№ {self.completed} · " + self.session.summary())
        self.accept()

    @staticmethod
    def available_cards():
        from garage.history import catalog

        return [c for c in catalog()[0].values() if not c.recognized and not c.legacy]

    def offer(self, cards):
        self.context.stage = "identity"
        self.controls()
        self.findChild(W.QScrollArea).hide()
        self.result.setPlainText("Новый автомобиль. Проверка уже сохранена.")
        self.binding = W.QWidget()
        name = W.QLineEdit()
        name.setObjectName("newName")
        name.setMaxLength(45)
        name.setPlaceholderText("Имя автомобиля")
        from garage.passport import title

        suggested = title({"fields": list(self.session.match.fields)})
        if suggested and len(suggested) <= 45:
            name.setText(suggested)
            name.selectAll()
        choice = combo(
            ["Новая карточка", *(f"№ {c.vehicle_id} · {c.name}" for c in cards)], 0
        )
        choice.currentIndexChanged.connect(lambda i: name.setEnabled(i == 0))

        def save():
            i = choice.currentIndex()
            key = cards[i - 1].vehicle_id if i else None
            value = None if key else name.text().strip()
            if not key and not value:
                name.setFocus()
                return
            self.binding.hide()
            self.findChild(W.QScrollArea).show()
            self.start(
                "bind",
                lambda: identity.attach(
                    self.session.session_id, self.session.match, value, existing=key
                ),
                "Сохраняем привязку…",
            )

        self.binding.setLayout(
            column(
                label("Новый автомобиль · проверка сохранена", "heading", True),
                label(
                    (
                        suggested + " · по справочнику. "
                        if suggested
                        else "Модель и комплектация неизвестны. "
                    )
                    + "Узнавать эту машину по VIN на этом компьютере? При выборе существующей карточки проверьте её номер.",
                    "muted",
                    True,
                ),
                choice,
                name,
                btn("Привязать к карточке", save, True),
                btn("Сохранить без привязки", self.complete),
            )
        )
        self.layout().insertWidget(0, self.binding)
        name.setFocus()

    def stop(self):
        if self.cancel:
            self.cancel.set()
            self.stop_button.setEnabled(False)
            self.result.setPlainText("Останавливаем чтение и ждём закрытия порта…")
            if self.recording is not None:
                self.bookmark.setEnabled(False)
                self.live_panel.notice.setText(self.result.toPlainText())
                self.live_panel.notice.show()
                self.live_panel.ensureWidgetVisible(self.live_panel.notice)

    def reject(self):
        if self.context.stage == "identity":
            self.complete()
            return
        if self.busy:
            self.pending_close = True
            self.stop()
        else:
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)


def tag(dlg, title, tone, ic):
    color = getattr(dlg.theme, tone)
    badge = frame(row(None, symbol(ic, color, 14), label(title), None, gap=6), "tag", 0)
    badge.setFixedHeight(26)
    badge.setStyleSheet(
        f"QFrame#tag{{background:#18{color[1:]};border-radius:7px;}} QLabel{{font-size:12px;font-weight:700;color:{color}}}"
    )
    return badge


class Wizard(Dialog):
    """Два шага на модели. Никаких обращений к Adapter или pySerial."""

    def __init__(self, win, endpoint):
        super().__init__(win, "Подключение адаптера")
        self.endpoint = endpoint
        self.tabs = frame(row(gap=5), pad=4)
        self.tabs.setObjectName("inset")
        for key, title in (("usb", "USB"), ("spp", "Bluetooth"), ("ble", "BLE")):
            button = self.action(
                "transport:" + key,
                title,
                "",
                lambda m=key: self.change(m),
                mode="plain" if key == endpoint.method else "ghost",
            )
            button.setFixedHeight(37)
            button.setCheckable(True)
            button.setChecked(key == endpoint.method)
            self.tabs.layout().addWidget(button)
        content = column(
            tag(self, "Шаг 1 из 2 · Симулятор", "sky", "plug"), self.tabs, gap=17
        )
        if endpoint.method == "usb":
            self.port = select("port", PORTS, endpoint.port, "Порт")
            self.baud = select(
                "baud", {b: number(b) for b in RATES}, endpoint.baud, "Скорость, бит/с"
            )
            fields = column if self.narrow else row
            content.addLayout(
                fields(
                    column(Ink("Порт", 13, 19, bold=True), self.port),
                    column(Ink("Скорость, бит/с", 13, 19, bold=True), self.baud),
                    gap=16,
                )
            )
            self.port.currentIndexChanged.connect(self.update_endpoint)
            self.baud.currentIndexChanged.connect(self.update_endpoint)
        else:
            caption = (
                "Сопряжённое устройство · Bluetooth Classic"
                if endpoint.method == "spp"
                else "Bluetooth Low Energy · Виртуальная служба"
            )
            device = frame(
                row(
                    symbol("bt", self.theme.sky, 22),
                    column(Ink(endpoint.device, 14, 21, bold=True), paragraph(caption)),
                    symbol("ok", self.theme.mint, 20),
                    gap=14,
                )
            )
            device.setMinimumHeight(107)
            content.addWidget(device)
        self.sim = select(
            "sim",
            {k: v[0] for k, v in CASES.items()},
            endpoint.case,
            "Сценарий подключения",
        )
        self.sim.currentIndexChanged.connect(self.update_endpoint)
        content.addWidget(
            frame(
                column(
                    row(
                        Ink("Сценарий подключения", 14, 21, bold=True),
                        symbol("flask", self.theme.sky, 17),
                    ),
                    self.sim,
                    gap=6,
                )
            )
        )
        content.addWidget(
            paragraph(
                "Нажмите «Проверить адаптер», чтобы получить его версию. Все устройства и ответы смоделированы. Garage Lab не использует USB и Bluetooth в демо-режиме.",
                height=64,
            )
        )
        body = column(content, gap=0)
        self.footer(body, "verify", "Проверить адаптер", "plug", self.verify, 186)
        self.present(
            body,
            (578 if endpoint.method == "usb" else 614) + (130 if self.narrow else 0),
        )

    def change(self, method):
        self.win.lab.close()
        Wizard(self.win, replace(self.endpoint, method=method))

    def update_endpoint(self):
        if self.endpoint.method == "usb":
            self.endpoint = replace(
                self.endpoint,
                port=self.port.currentData(),
                baud=self.baud.currentData(),
            )
        self.endpoint = replace(self.endpoint, case=self.sim.currentData())
        self.win.lab.close()

    def verify(self):
        self.win.lab.select(self.endpoint)
        Waiting(self.win)

    @staticmethod
    def consent(win):
        lab = win.lab
        e = lab.endpoint
        if lab.verified != e or lab.pending is not None:
            win.wizard()
            return
        dlg = Dialog(win, "Считать данные автомобиля?")
        private = CheckBox("Не запоминать автомобиль")
        private.setObjectName("private")
        private.setChecked(win.private)
        private.setMinimumHeight(19)
        opts = pairs(
            [
                ("Устройство", lab.version + " · " + METHODS[e.method]),
                ("Подключение", e.device),
                ("Сценарий", CASES[e.case][0]),
            ],
            dlg.narrow,
        )
        content = column(
            tag(dlg, "Шаг 2 из 2 · Адаптер ответил", "mint", "ok"),
            frame(opts),
            paragraph(
                "Garage Lab определит протокол, запросит VIN и прочитает параметры, группы кодов и стоп-кадр. Результат останется в учебной истории.",
                14,
                "text",
                46,
            ),
            private,
            notice(
                win.theme,
                "Все действия виртуальные. Согласие действует на одно чтение. Настройки приватности для следующей проверки можно изменить в разделе «Настройки».",
                height=92,
            ),
            gap=17,
        )
        body = column(content, gap=0)

        def read():
            if lab.verified != e or lab.endpoint != e or win.lab is not lab:
                win.wizard()
                return
            Waiting(win, lab.begin(), private.isChecked())

        def back():
            win.disconnect_demo()
            Wizard(win, e)

        dlg.footer(body, "read", "Считать данные", "scan", read, 165, back, "Назад")
        dlg.rejected.connect(lambda: lab.close() if lab.live is None else None)
        dlg.present(body, 610 if not dlg.narrow else 746)


class Waiting(Dialog):
    """Ожидание имитатора можно отменить, включая закрытие всего окна."""

    def __init__(self, win, ticket=None, private=False):
        super().__init__(win, "Подключение")
        self.ticket = ticket
        self.private = private
        self.lab = win.lab
        self.endpoint = self.lab.endpoint
        self.timer = C.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.complete)
        self.finished.connect(self.timer.stop)
        self.rejected.connect(self.cancel)
        title = "Читаем учебные показания…" if ticket else "Проверяем ответ ELM327…"
        body = column(
            row(symbol("reset", win.theme.amber, 22), Ink(title, 14, 23, bold=True)),
            paragraph("Учебные данные · " + METHODS[self.endpoint.method]),
            gap=17,
        )
        cancel = Button("cancel", "Отменить", "x", self.reject)
        self.actions["cancel"] = cancel
        body.addLayout(row(None, cancel))
        self.present(body, 246)
        self.timer.start(850 if ticket else 500)

    def cancel(self):
        if self.lab.pending is self.ticket and self.lab.endpoint == self.endpoint:
            if self.lab.live is None:
                self.lab.close()
            else:
                self.lab.pending = None

    def complete(self):
        win = self.win
        if win.sheet is not self or self.lab is not win.lab or not win.in_demo:
            return
        if self.lab.endpoint != self.endpoint or self.lab.pending is not self.ticket:
            self.reject()
            return
        self.accept()
        if self.ticket is None:
            if self.lab.verify():
                Wizard.consent(win)
            else:
                failure(win, True)
        else:
            sid = self.lab.finish(self.ticket, self.private)
            if sid is None:
                failure(win, False)
            else:
                win.show_result(sid)


def failure(win, adapter):
    win.disconnect_demo()
    setup = not adapter and win.lab.endpoint.case == "setup"
    dlg = Dialog(
        win,
        "Адаптер не найден"
        if adapter
        else "Настройка не завершена"
        if setup
        else "Автомобиль не ответил",
    )
    reason = (
        "Устройство не отвечает на проверку адаптера. Опрос машины не начат."
        if adapter
        else "ELM327 ответил. Связь с блоками автомобиля установить не удалось. Данные об ошибках не получены."
    )
    if setup:
        reason = (
            "Учебный адаптер отклонил команду настройки. Опрос автомобиля не начат."
        )
    detail = (
        "В демо выберите другой сценарий."
        if setup
        else "Проверьте выбранное устройство. В демо укажите доступный порт и другой сценарий."
        if adapter
        else "Проверьте подключение и положение зажигания по инструкции автомобиля. Для повторной попытки в демо смените сценарий."
    )
    body = column(
        column(
            notice(win.theme, reason, "hot", "warn", 71),
            paragraph(detail, 14, "text", 46),
            gap=17,
        ),
        gap=0,
    )
    dlg.footer(
        body,
        "connect",
        "К подключению",
        "plug",
        lambda: Wizard(win, win.lab.endpoint),
        164,
        cancel="На главную",
    )
    dlg.present(body, 332 if not dlg.narrow else 465)


def connected(win):
    lab = win.lab
    d = lab.records[lab.live]
    e = lab.sources[lab.live]
    dlg = Dialog(win, "Подключение")
    info = pairs(
        [
            ("Адаптер", METHODS[e.method] + " · " + lab.version),
            ("Устройство", e.device),
            (
                "Протокол",
                "K-Line · ISO 14230-4"
                if d.protocol == "K-Line"
                else "CAN · 11 бит · 500 кбит/с",
            ),
            ("Автомобиль", d.name),
        ],
        dlg.narrow,
    )
    body = column(
        info,
        dlg.action(
            "returnLive", "К подключённой машине", "car", win.return_live, mode="prime"
        ),
        dlg.action("connect", "Другое подключение", "plug", win.wizard),
        dlg.action("disconnect", "Завершить сеанс", "logout", win.disconnect_demo),
        gap=17,
    )
    dlg.present(body, 469 if not dlg.narrow else 512)
