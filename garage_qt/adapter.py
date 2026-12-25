"""Явный выбор, разовые согласия и ожидание закрытия порта вне потока окна."""

from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread

from PySide6 import QtCore as C, QtWidgets as W
from garage import PROFILES
from garage.engine import read_supported, read_basic
from garage.engine_log import last_session
from garage.usb import available_ports, BAUDS, check_adapter, CloseError, UsbError
from garage.usb_report import export_last
from .design import arrange, btn, card, combo, confirm, label, row, text_area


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
        self.resize(810, min(650, self.screen().availableGeometry().height() - 60))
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
        self.profile = combo(PROFILES.values(), -1, "Выберите машину")
        self.port.currentIndexChanged.connect(self.changed)
        self.baud.currentIndexChanged.connect(self.changed)
        self.profile.currentIndexChanged.connect(self.controls)
        self.scan_button = btn("Список портов", self.scan)
        self.probe_button = btn("Проверить адаптер", self.probe, True)
        self.maps = btn("Прочитать список", self.poll)
        self.basic = btn("Считать данные", lambda: self.poll(basic=True), True)
        self.history = btn("Последний сеанс", self.last)
        self.export = btn("Сохранить отчёт", self.save)
        self.note = label("", "muted", True)
        self.result = text_area(120)
        self.result.setPlainText(
            "Порты не запрашивались. Для просмотра истории достаточно выбрать машину."
        )
        self.stop_button = btn("Отменить", self.stop)
        self.close_button = btn("Закрыть", self.reject)
        lay = W.QVBoxLayout(self)
        arrange(
            lay,
            card(
                label("1    Проверка адаптера", "heading"),
                row(
                    self.scan_button, (self.port, 1), (self.baud, 1), self.probe_button
                ),
                label(
                    "Сверьте порт и скорость по инструкции. Проверка отправляет только ATI и закрывает порт.",
                    "muted",
                    True,
                ),
            ),
            card(
                label("2    Однократное чтение с автомобиля", "heading"),
                row((self.profile, 1), self.maps, self.basic),
                self.note,
            ),
            row(label("Журнал USB", "heading"), None, self.history, self.export),
            (self.result, 1),
            row(None, self.stop_button, self.close_button),
        )
        self.controls()

    def selection(self):
        i, j = self.port.currentIndex(), self.baud.currentIndex()
        if 0 <= i < len(self.ports) and 0 <= j < len(BAUDS):
            return self.ports[i], BAUDS[j]

    def controls(self):
        free = not self.busy
        for field in (self.baud, self.scan_button, self.profile):
            field.setEnabled(free)
        self.stop_button.setEnabled(self.busy and self.cancel is not None)
        self.port.setEnabled(free and bool(self.ports))
        self.probe_button.setEnabled(free and self.selection() is not None)
        chosen = free and self.profile.currentIndex() >= 0
        for field in (self.history, self.export):
            field.setEnabled(chosen)
        for field in (self.maps, self.basic):
            field.setEnabled(chosen and self.verified is not None)
        self.note.setText(
            "Разовое чтение требует отдельного подтверждения. Стирания ошибок нет."
            if self.verified
            else "Перед каждым чтением проверьте адаптер и выберите машину."
        )

    def changed(self):
        self.verified = None
        self.controls()

    def scan(self):
        if self.busy:
            return
        self.verified = None
        self.ports = ()
        self.port.clear()
        self.start("scan", available_ports, "Получаем список портов без открытия…")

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

    def poll(self, *, basic=False):
        i = self.profile.currentIndex()
        if self.busy or i < 0 or not self.verified or self.selection() != self.verified:
            return
        port, baud = self.verified
        key = tuple(PROFILES)[i]
        plan = (
            "список 0100, доступные обороты, температуру, скорость, коды 03, 07, 0A и стоп-кадр № 0 (режим 02)"
            if basic
            else "только список 0100 и заявленные продолжения, до восьми карт поддержки"
        )
        if not confirm(
            self,
            "Разрешить обращение к автомобилю?",
            f"{PROFILES[key]} · {port.name} · {baud} бит/с\n\nМашина стоит, стояночный тормоз включён, владелец согласен?\n\n"
            f"Garage повторно проверит адаптер, вернёт его рабочие параметры к стандартным, включит поиск протокола OBD-II и один раз запросит {plan}. "
            "Сеанс сохранится в журнале USB. Разрешить чтение?",
        ):
            self.result.setPlainText(
                "Чтение отменено. Запросы к машине не отправлялись."
            )
            return
        self.verified = None
        self.profile.setCurrentIndex(-1)
        cancel = Event()
        read = read_basic if basic else read_supported
        extra = {"basic_confirmed": True} if basic else {}
        self.start(
            "read",
            lambda: read(
                port,
                baud,
                key,
                confirmed=True,
                vehicle_confirmed=True,
                cancel=cancel,
                **extra,
            ),
            f"{PROFILES[key]} · {port.name} · Идёт чтение…",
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
        self.result.setPlainText(str(result))
        self.controls()
        if self.pending_close:
            self.pending_close = False
            if isinstance(result, CloseError):
                W.QMessageBox.warning(self, "Проверьте адаптер", str(result))
            else:
                self.reject()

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
