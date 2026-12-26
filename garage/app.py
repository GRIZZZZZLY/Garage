"""Настольное приложение Garage Lab. Работает без браузера и сервера."""

import sqlite3
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import PROFILES, __version__
from .drive import Drive
from .library import Library, ROOT
from .report_ui import Reports
from .sections import configuration, firmware, service
from .widgets import (
    BG,
    INK,
    MINT,
    MUTED,
    NAV,
    PALE,
    TEAL,
    box,
    button,
    label,
    nav_icon,
    row,
    style,
)

PAGES = (
    "Диагностика",
    "Мониторинг",
    "Обслуживание",
    "Конфигурация",
    "Прошивки",
    "Отчёты",
    "Проверка машин",
)


class GarageApp:
    def __init__(self, root, library, *, inspections=False):
        self.root = root
        self.library = library
        self.page = 6 if inspections else 0
        self.drafts = {}
        self.drive = None
        self.usb_dialog = None
        self.load_car(library.last_profile())
        style(root)
        self.brand = tk.PhotoImage(
            master=root, file=str(ROOT / "garage" / "brand.png")
        ).subsample(6)
        root.title(f"Garage Lab {__version__}   ·   Диагностика и обслуживание")
        if root.tk.call("tk", "windowingsystem") == "win32":
            ico = ROOT / "garage_qt" / "Garage.ico"
            if ico.is_file():
                root.iconbitmap(default=str(ico))
        root.geometry(
            f"{min(1200, root.winfo_screenwidth() - 40)}x{min(800, root.winfo_screenheight() - 90)}"
        )
        root.minsize(975, 605)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.sidebar = box(root, NAV, width=207)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        content = box(root)
        content.pack(fill="both", expand=True)
        self.head = row(content, padx=25, pady=(20, 15))
        self.view = tk.Canvas(content, highlightthickness=0, bg=BG)
        self.scroll = ttk.Scrollbar(content, orient="vertical", command=self.view.yview)
        self.scroll.pack(side="right", fill="y")
        self.view.pack(fill="both", expand=True)
        self.body = box(self.view, BG, padx=24, pady=1)
        self.window = self.view.create_window(0, 0, anchor="nw", window=self.body)
        self.view.bind(
            "<Configure>", lambda e: self.view.itemconfigure(self.window, width=e.width)
        )
        self.body.bind(
            "<Configure>",
            lambda _: self.view.configure(scrollregion=self.view.bbox("all")),
        )
        root.bind("<MouseWheel>", self.wheel)
        self.status = label(content, "", 13, MUTED)
        self.status.pack(side="bottom", fill="x", padx=24, pady=8, before=self.view)
        self.draw()

    def wheel(self, e):
        if (
            self.body.winfo_height() > self.view.winfo_height()
            and e.widget.winfo_class() not in ("Treeview", "TCombobox", "Scale")
        ):
            self.view.yview_scroll(-int(e.delta / 120), "units")

    def load_car(self, profile):
        car = self.library.car(profile)
        trip_id, seconds, metric = car.position()
        trip = car.trip(trip_id)
        self.car, self.trip, self.seconds, self.metric = car, trip, seconds, metric

    def save(self, snapshot=False):
        self.car.remember(self.trip.id, self.seconds, self.metric, snapshot=snapshot)

    def stop(self):
        if self.drive:
            self.drive.pause()

    def close(self):
        if self.usb_dialog is not None:
            self.usb_dialog.close(quit_app=True)
            return
        self.stop()
        try:
            self.save()
        except sqlite3.Error:
            if not messagebox.askyesno(
                "Garage Lab",
                "Не удалось запомнить позицию поездки. Закрыть окно без её сохранения?",
                parent=self.root,
                default="no",
            ):
                return
        self.root.destroy()

    def switch(self, profile):
        if profile != self.car.profile:
            self.stop()
            self.save()
            self.load_car(profile)
            self.draw()

    def choose(self, trip_id, seconds=None, metric=0):
        self.stop()
        trip = self.car.trip(trip_id)
        seconds = trip.record.selected_s if seconds is None else seconds
        self.car.remember(trip_id, seconds, metric)
        self.trip, self.seconds, self.metric = trip, seconds, metric
        self.draw()

    def import_file(self):
        self.stop()
        name = filedialog.askopenfilename(
            parent=self.root,
            title="Выберите учебную поездку",
            initialdir=ROOT / "examples",
            filetypes=[("Запись Garage Lab", "*.json")],
        )
        if name:
            trip = self.car.import_trip(Path(name))
            self.choose(trip.id)
            self.notify("Поездка доступна в библиотеке этой машины.")

    def notify(self, message):
        self.status.config(text=message, fg=TEAL)

    def navigate(self, page):
        self.stop()
        self.page = page
        self.draw()

    def side_item(self, text, selected, command, icon=None):
        bg = "#1c424b" if selected else NAV
        fg = MINT if selected else "#d2e0e6"
        strip = box(self.sidebar, bg, cursor="hand2", takefocus=True)
        strip.pack(fill="x", padx=11, pady=2)
        if icon is not None:
            nav_icon(strip, icon, fg).pack(side="left", padx=(12, 10), pady=10)
        else:
            label(strip, "●" if selected else "○", 16, fg).pack(
                side="left", padx=(15, 10), pady=9
            )
        label(strip, text, 14, fg, selected).pack(side="left")
        for w in (strip, *strip.winfo_children()):
            w.bind("<Button-1>", lambda _: command())
        strip.bind("<Return>", lambda _: command())
        strip.bind(
            "<FocusIn>",
            lambda _: strip.configure(highlightthickness=1, highlightbackground=MINT),
        )
        strip.bind("<FocusOut>", lambda _: strip.configure(highlightthickness=0))

    def menu(self):
        mark = row(self.sidebar, padx=21, pady=(16, 15))
        tk.Label(mark, image=self.brand, bg=NAV, borderwidth=0).pack(side="left")
        label(mark, "Garage", 21, "#ffffff", True).pack(side="left", padx=(8, 0))
        label(mark, " Lab", 21, "#ffba42", True).pack(side="left")
        label(self.sidebar, "АВТОМОБИЛЬ", 11, "#8baab6", True).pack(
            anchor="w", padx=25, pady=(0, 8)
        )
        for key, name in PROFILES.items():
            self.side_item(name, key == self.car.profile, lambda k=key: self.switch(k))
        label(self.sidebar, "РАЗДЕЛЫ", 11, "#8baab6", True).pack(
            anchor="w", padx=25, pady=(14, 6)
        )
        for i, name in enumerate(PAGES):
            self.side_item(name, i == self.page, lambda n=i: self.navigate(n), i)
        label(
            self.sidebar, f"Garage Lab {__version__}   /   SQLite", 13, "#95b3bf"
        ).pack(side="bottom", anchor="w", padx=23, pady=(0, 18))
        label(self.sidebar, "●  На этом компьютере", 13, MINT, True).pack(
            side="bottom", anchor="w", padx=23, pady=4
        )

    def draw(self):
        self.stop()
        self.drive = None
        self.reports = None
        self.inspections = None
        for parent in (self.sidebar, self.head, self.body):
            for widget in parent.winfo_children():
                widget.destroy()
        self.menu()
        label(self.head, PAGES[self.page], 27, INK, True).pack(side="left")
        badge = label(
            self.head,
            "Журнал USB   ·   Без подключения"
            if self.page == 6
            else "Симулятор   ·   Учебные данные",
            13,
            TEAL,
            True,
        )
        badge.configure(bg=PALE, padx=11, pady=6)
        badge.pack(side="left", padx=18)
        if self.page == 6:
            button(self.head, "USB ELM327", self.usb, primary=True).pack(side="right")
        elif self.page < 2:
            button(self.head, "+  Импорт поездки", self.import_file, primary=True).pack(
                side="right"
            )
        self.status.config(
            text=f"{PROFILES[self.car.profile]}   /   Локальная библиотека   /   Без подключения к автомобилю",
            fg=MUTED,
        )
        self.view.yview_moveto(0)
        if self.page < 2:
            self.drive = Drive(self, self.body)
        elif self.page == 5:
            self.reports = Reports(self, self.body)
        elif self.page == 6:
            from .inspection_ui import Inspections

            self.inspections = Inspections(self, self.body)
        else:
            (service, configuration, firmware)[self.page - 2](self, self.body)
        box(self.body, height=12).pack()

    def usb(self):
        from .usb_ui import UsbDialog

        self.stop()
        if self.usb_dialog is None:
            self.usb_dialog = UsbDialog(self)
        else:
            self.usb_dialog.win.lift()

    def handle_error(self, kind, error, tb):
        from .usb import UsbError

        self.stop()
        if isinstance(error, FileExistsError):
            text = "Файл уже существует. Выберите новое имя для экспорта."
        elif isinstance(error, (ValueError, UsbError)):
            text = str(error)
        elif isinstance(error, sqlite3.Error):
            text = "Не удалось выполнить операцию в SQLite. Проверьте доступ к базе."
        elif isinstance(error, OSError):
            text = "Не удалось прочитать или сохранить файл. Проверьте путь и права доступа."
        else:
            text = "Не удалось выполнить действие. Проверьте выбранные данные и повторите попытку."
        messagebox.showerror("Garage Lab", text, parent=self.root)


def run(path: Path, *, inspections=False):
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise ValueError(
            "Для запуска Garage Lab нужен графический сеанс с Tk."
        ) from exc
    root.withdraw()
    try:
        db = Library(path)
        try:
            app = GarageApp(root, db, inspections=inspections)
            root.report_callback_exception = app.handle_error
            root.deiconify()
            root.mainloop()
        finally:
            db.close()
    except Exception:
        root.destroy()
        raise
    return 0
