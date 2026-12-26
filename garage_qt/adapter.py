"""Явный выбор, разовые согласия и ожидание закрытия порта вне потока окна."""

from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread

from dataclasses import replace

from PySide6 import QtCore as C, QtWidgets as W
from garage import PROFILES
from garage.engine import (
    Session,
    read_monitor,
    read_supported,
    read_basic,
    read_vehicle,
)
from garage import identity
from garage.engine_log import last_session
from garage.transports import discover
from garage.usb import BAUDS, check_adapter, CloseError, UsbError
from garage.usb_report import export_last
from .dialogs import Dialog, frame, notice, pairs, paragraph, select, symbol
from .widgets import Ink, Button
from .simulation import CASES, METHODS, PORTS, RATES
from .overview_data import number
from .design import (
    CheckBox,
    column,
    arrange,
    btn,
    card,
    combo,
    confirm,
    label,
    row,
    text_area,
)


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
        self.setWindowTitle("Garage · USB ELM327")
        screen = self.screen().availableGeometry()
        self.resize(
            min(830, parent.width(), screen.width() - 30),
            min(670, parent.height(), screen.height() - 60),
        )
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
        self.remember = CheckBox("Узнать машину по VIN")
        self.remember.setToolTip(
            "Только при согласии. Сохраняется локальный признак, без самого VIN."
        )
        self.remember.setEnabled(not parent.private)
        self.old = CheckBox("Журнал с ручным выбором машины")
        self.old.toggled.connect(self.legacy)
        self.profile.hide()
        self.port.currentIndexChanged.connect(self.changed)
        self.baud.currentIndexChanged.connect(self.changed)
        self.profile.currentIndexChanged.connect(self.controls)
        self.scan_button = btn("Список портов", self.scan)
        self.probe_button = btn("Проверить адаптер", self.probe, True)
        self.maps = btn("Список параметров", self.poll)
        self.basic = btn("Считать данные", lambda: self.poll(basic=True), True)
        self.bookmark = btn("Заметил проблему", self.mark)
        self.recording = None
        self.capture = btn("Запись 60 с", self.record)
        self.history = btn("Последний сеанс", self.last)
        self.export = btn("Сохранить отчёт", self.save)
        self.note = label("", "muted", True)
        self.result = text_area(120)
        self.result.setAccessibleName("Результат проверки USB")
        self.result.setPlainText(
            "Порты не запрашивались. Для просмотра результатов откройте «История»."
        )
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

        arrange(
            lay,
            card(
                label("1    Проверка адаптера", "heading"),
                line(
                    self.scan_button, (self.port, 1), (self.baud, 1), self.probe_button
                ),
                label(
                    "Сверьте порт и скорость по инструкции. Проверка отправляет только ATI и закрывает порт.",
                    "muted",
                    True,
                ),
            ),
            card(
                label("2    Чтение с автомобиля", "heading", True),
                line(self.remember, None, self.maps, self.basic, self.capture),
                self.note,
            ),
            line(self.old, (self.profile, 1), None, self.history, self.export),
            (self.result, 1),
        )
        scroll.setWidget(pane)
        frame.addWidget(scroll, 1)
        frame.addLayout(line(self.bookmark, None, self.stop_button, self.close_button))
        self.legacy(False)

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

    def controls(self):
        free = not self.busy
        for field in (self.baud, self.scan_button, self.profile):
            field.setEnabled(free)
        self.bookmark.setVisible(self.busy and self.recording is not None)
        self.stop_button.setEnabled(self.busy and self.cancel is not None)
        self.port.setEnabled(free and bool(self.ports))
        self.probe_button.setEnabled(free and self.selection() is not None)
        self.old.setEnabled(free)
        self.remember.setEnabled(
            free and not self.old.isChecked() and not self.parent().private
        )
        chosen = free and self.profile.currentIndex() >= 0
        for field in (self.history, self.export):
            field.setEnabled(chosen)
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
            note = "Адаптер проверен. Для чтения потребуется отдельное подтверждение. Стирания ошибок нет."
        elif self.selection():
            note = "Порт и скорость выбраны. Проверьте адаптер перед чтением."
        elif self.ports:
            note = "Выберите порт и скорость по инструкции к адаптеру."
        else:
            note = "Начните со списка портов. Поиск не открывает порт."
        self.note.setText(note)

    def changed(self):
        self.verified = None
        self.controls()

    def scan(self):
        if self.busy:
            return
        self.verified = None
        self.ports = ()
        self.port.clear()
        self.start(
            "scan", lambda: discover("usb"), "Получаем список портов без открытия…"
        )

    def probe(self):
        selection = self.selection()
        if self.busy or not selection:
            return
        self.changed()
        port, baud = selection
        if not confirm(
            self,
            "Проверить адаптер?",
            f"{port.name} · {baud} бит/с\n\nЭто порт USB ELM327? Открыть его, один раз запросить версию командой ATI и закрыть?",
        ):
            return
        cancel = Event()
        self.probing = selection
        self.start(
            "probe",
            lambda: check_adapter(port, baud, confirmed=True, cancel=cancel),
            "Проверяем адаптер…",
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

    def record(self):
        if (
            self.busy
            or not self.verified
            or self.selection() != self.verified
            or self.old.isChecked()
        ):
            return
        port, baud = self.verified
        if not confirm(
            self,
            "Разрешить мониторинг на 60 секунд?",
            f"{port.name} · {baud} бит/с. Машина стоит, стояночный тормоз включён, есть согласие владельца? Будут проверены адаптер и карты поддержки, затем по очереди запрошены до восьми заявленных параметров двигателя. Без VIN. Для остановки нажмите «Отменить». Запись сохранится в истории.",
        ):
            return
        cancel = Event()
        self.verified = None
        from garage.series import Capture

        self.recording = Capture()
        self.start(
            "read",
            lambda: read_monitor(
                port,
                baud,
                confirmed=True,
                vehicle_confirmed=True,
                monitor_confirmed=True,
                cancel=cancel,
                capture=self.recording,
            ),
            "Записываем показания. Нажмите «Отменить» для остановки…",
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
        if vin:
            plan += ", поддержку VIN (0900) и при наличии VIN (0902) для локального распознавания"
        if not confirm(
            self,
            "Разрешить обращение к автомобилю?",
            f"{name} · {port.name} · {baud} бит/с\n\nМашина стоит, стояночный тормоз включён, владелец согласен?\n\n"
            f"Garage повторно проверит адаптер, вернёт его рабочие параметры к стандартным, включит поиск протокола OBD-II и один раз запросит {plan}. "
            "Сеанс сохранится в журнале USB. Разрешить чтение?",
        ):
            self.result.setPlainText(
                "Чтение отменено. Запросы к машине не отправлялись."
            )
            return
        self.verified = None
        self.profile.setCurrentIndex(-1)
        self.remember.setChecked(False)
        cancel = Event()
        read = read_basic if basic else read_supported
        extra = {"basic_confirmed": True} if basic else {}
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
        self.kind = kind
        self.busy = True
        self.cancel = cancel
        self.controls()
        self.result.setPlainText(caption)
        try:
            Thread(target=_work, args=(self.out, task), daemon=False).start()
        except RuntimeError:
            self.out.put((False, UsbError("Не удалось запустить операцию.")))
        self.timer.start(30)

    def finish(self):
        try:
            ok, result = self.out.get_nowait()
        except Empty:
            return
        self.timer.stop()
        self.recording = None
        self.busy = False
        cancelled = self.cancel and self.cancel.is_set()
        self.cancel = None
        if ok and self.kind == "scan":
            self.ports = result
            self.port.addItems([p.name for p in result])
            self.port.setCurrentIndex(-1)
            result = (
                "Выберите порт и скорость вручную."
                if result
                else "Доступных портов нет."
            )
        elif ok and self.kind == "probe" and not cancelled:
            if self.probing == self.selection():
                self.verified = self.probing
        if ok and isinstance(result, Session):
            session = result
            result = f"№ {session.session_id} · " + session.summary()
            match = session.match
            if (
                match
                and match.token
                and not match.vehicle
                and not (cancelled or self.pending_close)
            ):
                name, yes = W.QInputDialog.getText(
                    self,
                    "Новый автомобиль",
                    "Имя до 45 знаков. Сохранить распознавание для будущих проверок?\nОтмена оставит запись без привязки.",
                )
                if yes and name.strip():
                    self.start(
                        "bind",
                        lambda: self.link(session, name, result),
                        "Сохраняем карточку…",
                    )
                    return
            elif match and match.vehicle:
                result += f"\nРаспознана карточка № {match.vehicle}."
        self.result.setPlainText(str(result))
        self.controls()
        if self.pending_close:
            self.pending_close = False
            if isinstance(result, CloseError):
                W.QMessageBox.warning(self, "Проверьте адаптер", str(result))
            else:
                self.reject()

    @staticmethod
    def link(session, name, summary):
        key = identity.attach(session.session_id, session.match, name)
        return summary + f"\nСохранена карточка № {key}."

    def stop(self):
        if self.cancel:
            self.cancel.set()
            self.stop_button.setEnabled(False)
            self.result.setPlainText("Останавливаем чтение и ждём закрытия порта…")

    def reject(self):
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


def choose_connection(win):
    dlg = Dialog(win, "Подключить адаптер")
    body = column(
        notice(
            win.theme,
            "В демо можно проверить виртуальный адаптер и прочитать учебные данные. Устройства не требуются.",
            "sky",
            "flask",
            72,
        ),
        dlg.action(
            "connect", "Пройти подключение в демо", "flask", win.wizard, mode="prime"
        ),
        paragraph(
            "Для USB выберите порт и скорость. Распознавание по VIN включается отдельно. Реальные SPP и BLE пока не подтверждены.",
            height=64,
        ),
        dlg.action("usb", "Открыть проверку USB", "usb", win.open_usb),
        gap=17,
    )
    dlg.present(body, 388 if not dlg.narrow else 466)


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
                "Нажмите «Проверить адаптер», чтобы получить его версию. Все устройства и ответы смоделированы. Garage не использует USB и Bluetooth в демо-режиме.",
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
                "Garage определит протокол, запросит VIN и прочитает параметры, группы кодов и стоп-кадр. Результат останется в учебной истории.",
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
    dlg = Dialog(win, "Адаптер не найден" if adapter else "Автомобиль не ответил")
    reason = (
        "Устройство не отвечает на проверку адаптера. Опрос машины не начат."
        if adapter
        else "ELM327 ответил. Связь с блоками автомобиля установить не удалось. Данные об ошибках не получены."
    )
    detail = (
        "Проверьте выбранное устройство. В демо укажите доступный порт и другой сценарий."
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
