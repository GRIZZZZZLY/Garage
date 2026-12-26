"""Отдельные действия для адаптера и автомобиля. Рабочий поток не обращается к Tk."""

import tkinter as tk
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread
from tkinter import filedialog, messagebox, ttk

from . import PROFILES
from .engine import read_basic, read_supported
from .engine_log import last_session
from .usb import BAUDS, CloseError, UsbError, available_ports, check_adapter
from .usb_report import export_last
from .widgets import (
    BG,
    INK,
    LINE,
    MUTED,
    TEAL,
    WARN,
    box,
    button,
    font,
    label,
    panel,
    row,
)


def _work(queue, task):
    try:
        queue.put(task())
    except UsbError as exc:
        queue.put(type(exc)(str(exc)))
    except Exception:
        queue.put(UsbError("Сбой драйвера. Результат проверки неизвестен."))


class UsbDialog:
    def __init__(self, app):
        self.app = app
        self.ports = ()
        self.verified = None
        self.vehicle = False
        self.busy = False
        self.closing = False
        self.quit_app = False
        self.win = tk.Toplevel(app.root)
        self.win.title("Garage Lab · USB ELM327")
        self.win.configure(bg=BG)
        self.win.transient(app.root)
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda _: self.close())

        main = box(self.win, padx=22, pady=16)
        main.pack(fill="both", expand=True)
        tabs = row(main, pady=(0, 14))
        self.to_adapter = button(tabs, "1   Адаптер", lambda: self.show(False))
        self.to_adapter.pack(side="left", padx=(0, 6))
        self.to_vehicle = button(
            tabs, "2   Параметры двигателя", lambda: self.show(True)
        )
        self.to_vehicle.pack(side="left")
        for tab in (self.to_adapter, self.to_vehicle):
            tab.unbind("<Enter>")
            tab.unbind("<Leave>")
        self.adapter_view = body = box(main)
        self.engine_view = box(main)
        body.pack(fill="both", expand=True)
        label(body, "Проверка USB ELM327", 23, INK, True).pack(anchor="w")
        label(
            body, "Физический адаптер   /   Без опроса автомобиля", 14, TEAL, True
        ).pack(anchor="w", pady=(3, 16))

        fields = panel(body)
        label(fields, "1   Выберите порт адаптера", 15, INK, True).pack(anchor="w")
        line = row(fields, pady=(8, 15))
        self.refresh = button(line, "Обновить список", self.scan)
        self.refresh.pack(side="right", padx=(10, 0))
        self.port = ttk.Combobox(line, state="disabled", width=33, font=font(14))
        self.port.pack(side="left", expand=True, fill="x")
        self.port.bind("<<ComboboxSelected>>", self.changed)
        label(
            fields, "2   Укажите скорость по инструкции адаптера", 15, INK, True
        ).pack(anchor="w")
        line = row(fields, pady=(8, 0))
        self.baud = ttk.Combobox(
            line, state="readonly", values=BAUDS, width=12, font=font(14)
        )
        self.baud.pack(side="left")
        self.baud.bind("<<ComboboxSelected>>", self.changed)
        label(line, "бит/с", 14, MUTED).pack(side="left", padx=10)

        status = panel(body, pady=(10, 0))
        label(status, "Состояние", 14, MUTED, True).pack(anchor="w")
        self.note = label(status, "", 14, INK, wraplength=465, width=58, height=4)
        self.note.pack(anchor="w")
        self.note.config(
            text="Нажмите «Обновить список». Программа покажет USB-порты без открытия. Выбор порта не запускает обмен."
        )
        self._engine_fields()
        footer = row(main, pady=(16, 0))
        footer.pack(side="bottom")
        self.start = button(footer, "Проверить адаптер", self.probe, primary=True)
        self.start.unbind("<Enter>")
        self.start.unbind("<Leave>")
        self.start.config(disabledforeground=MUTED)
        self.start.pack(side="right")
        self.read = button(footer, "Прочитать список", self.poll)
        self.basic = button(
            footer, "Считать данные", lambda: self.poll(basic=True), primary=True
        )
        for action in (self.read, self.basic):
            action.unbind("<Enter>")
            action.unbind("<Leave>")
            action.config(disabledforeground=MUTED)
        self.dismiss = button(footer, "Закрыть", self.close)
        self.dismiss.pack(side="left")
        self.controls()
        self.win.update_idletasks()
        x = (
            app.root.winfo_rootx()
            + (app.root.winfo_width() - self.win.winfo_reqwidth()) // 2
        )
        y = (
            app.root.winfo_rooty()
            + (app.root.winfo_height() - self.win.winfo_reqheight()) // 2
        )
        self.win.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.win.grab_set()
        self.refresh.focus_set()

    def _engine_fields(self):
        body = self.engine_view
        label(body, "Данные двигателя · OBD-II", 22, INK, True).pack(anchor="w")
        self.connection = label(body, "", 14, TEAL, True, wraplength=500)
        self.connection.pack(anchor="w", pady=(3, 12))
        fields = panel(body)
        label(fields, "Выберите автомобиль для журнала USB", 15, INK, True).pack(
            anchor="w"
        )
        line = row(fields, pady=(8, 0))
        self.profile = ttk.Combobox(
            line,
            state="readonly",
            values=(*PROFILES.values(), "Без профиля"),
            width=20,
            font=font(14),
        )
        self.profile.pack(side="left", expand=True, fill="x")
        self.profile.bind("<<ComboboxSelected>>", self.profile_changed)
        self.export = button(line, "Сохранить отчёт", self.save)
        self.export.pack(side="right", padx=(8, 0))
        self.last = button(line, "Последний сеанс", self.history)
        self.last.pack(side="right", padx=(10, 0))
        area = panel(body, pady=(10, 0))
        scroll = ttk.Scrollbar(area)
        scroll.pack(side="right", fill="y")
        self.result = tk.Text(
            area,
            wrap="word",
            height=13,
            width=62,
            font=font(14),
            relief="flat",
            fg=INK,
            yscrollcommand=scroll.set,
        )
        scroll.config(command=self.result.yview)
        self.result.pack(fill="both", expand=True)

    def display(self, text, color=INK):
        self.result.config(state="normal", fg=color)
        self.result.delete("1.0", "end")
        self.result.insert("1.0", text)
        self.result.config(state="disabled")
        self.result.yview_moveto(0)

    def show(self, vehicle):
        if self.busy or self.vehicle == vehicle:
            return
        self.vehicle = vehicle
        if vehicle:
            self.adapter_view.pack_forget()
            self.start.pack_forget()
            self.engine_view.pack(fill="both", expand=True)
            self.basic.pack(side="right")
            self.read.pack(side="right", padx=(6, 8))
            self.profile.set("")
            self.profile_changed()
        else:
            self.engine_view.pack_forget()
            self.read.pack_forget()
            self.basic.pack_forget()
            self.adapter_view.pack(fill="both", expand=True)
            self.start.pack(side="right")
        self.controls()

    def profile_changed(self, _=None):
        instruction = (
            "Проверьте выбранную машину. Для чтения понадобится отдельное подтверждение."
            if self.verified
            else "Сначала проверьте адаптер на первой вкладке. Для чтения понадобится отдельное подтверждение."
        )
        self.display(
            "«Прочитать список» — только поддерживаемые параметры.\n\n"
            "«Считать данные» — обороты, температура, скорость, три группы кодов и стоп-кадр № 0, если они доступны.\n\n"
            f"{instruction}\n\nБез подключения можно посмотреть последний сеанс и сохранить отчёт о последнем чтении данных."
        )
        self.controls()

    def history(self):
        i = self.profile.current()
        if 0 <= i < len(PROFILES) and not self.busy:
            profile = tuple(PROFILES)[i]
            self.run(lambda: last_session(profile), "Открываем журнал USB…")

    def save(self):
        i = self.profile.current()
        if self.busy or not 0 <= i < len(PROFILES):
            return
        profile = tuple(PROFILES)[i]
        folder = filedialog.askdirectory(
            parent=self.win,
            mustexist=True,
            title=f"{PROFILES[profile]} · Папка для отчёта и записи последнего сеанса USB",
        )
        if folder:
            self.run(
                lambda: export_last(profile, Path(folder)), "Готовим отчёт и запись…"
            )

    def poll(self, *, basic=False):
        i = self.profile.current()
        if self.busy or i < 0 or self.verified is None:
            return
        port, baud = self.verified
        profile = (*PROFILES, None)[i]
        plan = (
            "один раз запросит список 0100, доступные обороты, температуру и скорость, "
            "коды 03, 07, 0A и стоп-кадр № 0 (режим 02). Стирания ошибок нет."
            if basic
            else "отправит 0100 и только заявленные продолжения (до 8 карт)."
        )
        question = (
            "Считать показания, коды и стоп-кадр?"
            if basic
            else "Прочитать список параметров?"
        )
        if not messagebox.askyesno(
            "Разрешить обращение к автомобилю?",
            f"{PROFILES.get(profile, 'Без профиля')} · {port.name} · {baud} бит/с\n\n"
            "Машина стоит, стояночный тормоз включён и владелец согласен?\n\n"
            "Garage Lab повторно проверит адаптер, вернёт его рабочие параметры к стандартным, "
            f"включит поиск протокола OBD-II и {plan} "
            f"Результат сохранится отдельно в журнале USB.\n\n{question}",
            parent=self.win,
            default="no",
        ):
            self.display("Чтение отменено. Запросы к машине не отправлялись.")
            return
        cancel = Event()
        self.verified = None
        self.note.config(text="Для нового сеанса снова проверьте адаптер.", fg=INK)
        read = read_basic if basic else read_supported
        extra = {"basic_confirmed": True} if basic else {}
        self.run(
            lambda: read(
                port,
                baud,
                profile,
                confirmed=True,
                vehicle_confirmed=True,
                cancel=cancel,
                **extra,
            ),
            f"{PROFILES.get(profile, 'Без профиля')} · {port.name}\nИдёт разовое чтение данных…"
            if basic
            else f"{PROFILES.get(profile, 'Без профиля')} · {port.name}\nИдёт однократное чтение карт поддержки…",
            cancel,
        )

    def controls(self):
        for tab, active in (
            (self.to_vehicle, self.vehicle),
            (self.to_adapter, not self.vehicle),
        ):
            tab.config(
                state="disabled" if self.busy or active else "normal",
                bg=TEAL if active else LINE,
                disabledforeground="white" if active else MUTED,
            )
        self.profile.config(state="disabled" if self.busy else "readonly")
        chosen = self.profile.current() >= 0 and not self.busy
        self.last.config(
            state="normal"
            if chosen and self.profile.current() < len(PROFILES)
            else "disabled"
        )
        self.export.config(
            state="normal"
            if chosen and self.profile.current() < len(PROFILES)
            else "disabled"
        )
        ready = chosen and self.verified is not None
        self.read.config(state="normal" if ready else "disabled")
        self.basic.config(
            state="normal" if ready else "disabled", bg=TEAL if ready else LINE
        )
        status = "USB ELM327 · для нового чтения нужна проверка адаптера"
        if self.verified:
            status = f"Проверен {self.verified[0].name} · {self.verified[1]} бит/с"
        elif self.vehicle and self.busy and self.cancel is not None:
            status = "USB ELM327 · идёт обмен"
        self.connection.config(text=status)
        self.port.config(
            state="readonly" if self.ports and not self.busy else "disabled"
        )
        self.baud.config(state="disabled" if self.busy else "readonly")
        self.refresh.config(state="disabled" if self.busy else "normal")
        selected = self.port.current() >= 0 and self.baud.current() >= 0
        enabled = selected and not self.busy
        self.start.config(
            state="normal" if enabled else "disabled", bg=TEAL if enabled else LINE
        )
        self.dismiss.config(text="Отменить" if self.busy else "Закрыть")

    def changed(self, _=None):
        self.verified = None
        self.note.config(
            text="После подтверждения Garage Lab один раз запросит версию адаптера командой ATI и закроет порт.",
            fg=INK,
        )
        self.controls()

    def scan(self):
        if self.busy:
            return
        self.verified = None
        self.ports = ()
        self.port.set("")
        self.port.config(values=())
        self.run(available_ports, "Получаем список портов без открытия…")

    def probe(self):
        i, j = self.port.current(), self.baud.current()
        if self.busy or i < 0 or j < 0:
            return
        selected, baud = self.ports[i], BAUDS[j]
        self.verified = None
        if not messagebox.askyesno(
            "Проверить физический адаптер?",
            f"{selected.name} · {baud} бит/с\n\n"
            "Убедитесь, что выбран именно USB ELM327 и он получает штатное питание. "
            "Garage Lab откроет этот порт, отправит только ATI и закроет порт.\n\nПродолжить?",
            parent=self.win,
            default="no",
        ):
            self.note.config(text="Проверка отменена. Порт не открывался.", fg=MUTED)
            return
        cancel = Event()
        self.run(
            lambda: check_adapter(selected, baud, confirmed=True, cancel=cancel),
            f"Проверяем {selected.name} · {baud} бит/с…",
            cancel,
        )

    def run(self, task, message, cancel=None):
        self.cancel = cancel
        self.busy = True
        self.controls()
        if self.vehicle:
            self.display(message)
        else:
            self.note.config(text=message, fg=INK)
        self.queue = SimpleQueue()
        Thread(target=_work, args=(self.queue, task), daemon=False).start()
        self.win.after(40, self.finish)

    def finish(self):
        try:
            result = self.queue.get_nowait()
        except Empty:
            self.win.after(40, self.finish)
            return
        self.busy = False
        if isinstance(result, CloseError):
            messagebox.showerror("USB ELM327", str(result), parent=self.win)
            self.close()
            return
        if self.closing:
            self.close()
            return
        if self.vehicle:
            self.display(str(result), WARN if isinstance(result, UsbError) else INK)
        elif isinstance(result, UsbError):
            self.note.config(text=str(result), fg=WARN)
        elif isinstance(result, tuple):
            self.ports = result
            self.port.config(values=[p.name for p in result])
            self.note.config(
                text="Выберите порт и скорость. Порты не открывались."
                if result
                else "Подходящие USB-порты не найдены. Проверьте драйвер, кабель и подключение, затем обновите список.",
                fg=INK if result else WARN,
            )
        else:
            self.verified = self.ports[self.port.current()], BAUDS[self.baud.current()]
            self.note.config(text=result, fg=TEAL)
        self.controls()

    def close(self, *, quit_app=False):
        self.quit_app |= quit_app
        if self.busy:
            self.closing = True
            if self.cancel is not None:
                self.cancel.set()
            if self.vehicle:
                self.display("Завершаем чтение…", MUTED)
            else:
                self.note.config(text="Завершаем проверку…", fg=MUTED)
            return
        self.win.destroy()
        self.app.usb_dialog = None
        if self.quit_app:
            self.app.close()
        elif self.app.inspections is not None:
            self.app.inspections.refresh()
