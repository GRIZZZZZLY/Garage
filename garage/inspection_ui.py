"""Рабочее окно проверки машин. Просмотр истории и файлов не открывает порт."""

import json
import tkinter as tk
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import PROFILES
from .inspection_text import SAMPLES, STEPS, session_title as _title
from .engine_log import session_rows, all_sessions, session_name
from .history import record_text
from .inspection import (
    FIELDS,
    eligible,
    progress,
    review_text,
    save_review,
    save_vehicle,
    saved_review,
    vehicle,
)
from .library import ROOT
from .obd import CODES, LIVE, UNITS
from .pids import KEY_PIDS
from .preflight import check_computer
from .usb import UsbError
from .usb_report import export_session, replay
from .widgets import (
    BG,
    INK,
    LINE,
    MUTED,
    PALE,
    PAPER,
    TEAL,
    WARN,
    box,
    button,
    combo,
    font,
    label,
    panel,
    row,
    text_window,
)


def _dialog(root, title):
    win = tk.Toplevel(root)
    win.title("Garage Lab · " + title)
    win.configure(bg=BG, padx=22, pady=16)
    win.transient(root)
    win.resizable(False, False)
    win.bind("<Escape>", lambda _: win.destroy())
    label(win, title, 19, INK, True).pack(anchor="w", pady=(0, 8))
    win.grab_set()

    return win


def _center(win):
    root = win.master
    win.update_idletasks()
    x = root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2
    y = (
        root.winfo_rooty()
        + (root.winfo_height() - max(575, win.winfo_reqheight())) // 2
    )
    win.geometry(f"+{max(0, x)}+{max(0, y)}")


def _entry(parent, title, value=""):
    line = row(parent, pady=2)
    label(line, title, 14, INK, width=28).pack(side="left")
    entry = ttk.Entry(line, width=36, font=font(14))
    entry.insert(0, value)
    entry.pack(side="right", fill="x", expand=True)
    return entry


class Inspections:
    def __init__(self, app, body):
        self.app = app
        self.profile = app.car.profile
        self.name = PROFILES[self.profile]
        self.cards = {}
        self.whole_log = False
        self.selected = None
        self.rows = []
        cards = row(body)
        for i, (profile, name) in enumerate(PROFILES.items()):
            cards.columnconfigure(i, weight=1, uniform="car")
            active = profile == self.profile
            area = box(
                cards,
                PALE if active else PAPER,
                padx=16,
                pady=11,
                highlightthickness=1,
                highlightbackground=TEAL if active else LINE,
                cursor="hand2",
            )
            area.grid(row=0, column=i, sticky="nsew", padx=(0, 6) if not i else (6, 0))
            label(area, name, 17, TEAL if active else INK, True).pack(anchor="w")
            self.cards[profile] = label(area, "", 14, MUTED, wraplength=285)
            self.cards[profile].pack(anchor="w", pady=(4, 0))
            for w in (area, *area.winfo_children()):
                w.bind("<Button-1>", lambda _, p=profile: app.switch(p))
        actions = row(body, pady=(12, 12))
        for name, action in (
            ("Учебный пример", self.example),
            ("Открыть запись", self.open_record),
            ("Проверка ПК", self.check),
            ("Карточка машины", self.edit_vehicle),
            ("Порядок проверки", self.help),
        ):
            choice = button(actions, name, action)
            choice.config(padx=10)
            choice.pack(side="left", padx=(0, 6))
        area = panel(body)
        self.heading = label(area, "", 17, INK, True)
        self.heading.pack(anchor="w")
        line = row(area, pady=(10, 12))
        self.select = combo(line, [], width=26, on_select=self.show)
        self.select.pack(side="left", expand=True, fill="x")
        self.save = button(line, "Отчёт и запись", self.export)
        self.save.pack(side="right", padx=(6, 0))
        self.verify = button(line, "Сверить", self.verify_record)
        self.verify.pack(side="right", padx=(6, 0))
        button(line, "Журнал", self.refresh).pack(side="right", padx=(6, 0))
        self.all_button = button(line, "Все машины", self.toggle_log)
        self.all_button.pack(side="right", padx=(6, 0))
        frame = row(area)
        scroll = ttk.Scrollbar(frame)
        scroll.pack(side="right", fill="y")
        self.result = tk.Text(
            frame,
            relief="flat",
            wrap="word",
            height=17,
            width=50,
            bg=PAPER,
            fg=INK,
            font=font(15),
            spacing1=2,
            yscrollcommand=scroll.set,
        )
        self.result.pack(fill="both", expand=True)
        scroll.config(command=self.result.yview)
        self.result.tag_configure("section", foreground=TEAL, font=font(15, True))
        self.result.tag_configure("note", foreground=WARN)
        self.refresh()

    def display(self, heading, text, record=None):
        self.selected = record
        if record is None:
            self.select.set(
                "Выберите сеанс USB" if self.rows else "Сеансов USB пока нет"
            )
        basic = False
        if record is not None:
            try:
                basic = json.loads(record["details"]).get("kind") == "basic" and bool(
                    record["protocol"]
                )
            except (ValueError, AttributeError, TypeError, RecursionError):
                pass
        self.save.config(state="normal" if basic else "disabled")
        self.verify.config(
            state="normal"
            if basic and record["status"] in ("ok", "partial")
            else "disabled"
        )
        self.heading.config(text=heading)
        self.result.config(state="normal")
        self.result.delete("1.0", "end")
        for line in text.splitlines():
            tag = ""
            if line.startswith(
                (
                    "Ответ ",
                    "Коды неисправностей",
                    "Стоп-кадр",
                    "ЭБУ двигателя",
                    "1. ",
                    "2. ",
                    "3. ",
                    "4. ",
                )
            ):
                tag = "section"
            if any(
                word in line
                for word in (
                    "УЧЕБНЫЕ",
                    "не завершено",
                    "расхождени",
                    "Нет данных",
                    "не проверен",
                    "ошибк",
                    "нет ответа",
                )
            ):
                tag = "note"
            self.result.insert("end", line + "\n", tag)
        self.result.config(state="disabled")
        self.result.yview_moveto(0)

    def toggle_log(self):
        self.whole_log = not self.whole_log
        self.all_button.config(text="По профилю" if self.whole_log else "Все машины")
        self.refresh()

    def refresh(self, number=None):
        self.rows = []
        self.app.status.config(
            text=f"{self.name}   /   Проверка машин   /   Порты не открыты", fg=MUTED
        )
        error = None
        for profile, card in self.cards.items():
            try:
                rows = session_rows(profile)
                status = progress(profile, rows)
                card.config(
                    text=status, fg=TEAL if status.startswith("Проверено") else MUTED
                )
                if profile == self.profile:
                    self.rows = rows
            except UsbError as exc:
                card.config(text="Журнал недоступен", fg=WARN)
                if profile == self.profile:
                    error = str(exc)
        if self.whole_log and not error:
            self.rows = all_sessions()
        self.select.config(
            values=[
                (session_name(r) + " · " if self.whole_log else "") + _title(r)
                for r in self.rows
            ],
            state="readonly" if self.rows else "disabled",
        )
        if error:
            self.display(self.name, error)
        elif number is not None and not any(r["id"] == number for r in self.rows):
            self.display("Проверка недоступна", "Этой записи нет в журнале.")
        elif self.rows:
            i = next((i for i, r in enumerate(self.rows) if r["id"] == number), 0)
            self.select.current(i)
            self.show(i)
        else:
            self.display(
                self.name + "  ·  С чего начать",
                "1. Посмотрите результат без адаптера\nНажмите «Учебный пример». Garage Lab покажет показания, коды и стоп-кадр двух вымышленных блоков.\n\n"
                "2. Подготовьте ноутбук и автомобиль\nВыполните «Проверку ПК» и заполните известные поля карточки машины. Условия подключения перечислены в «Порядке проверки».\n\n"
                "3. После поездки или проверки\nВыберите сеанс из журнала или откройте сохранённую запись JSON. Учебные данные не влияют на статус автомобиля.",
            )

    def show(self, index):
        if not 0 <= index < len(self.rows):
            return
        record = self.rows[index]
        review, _ = review_text(record, private=True)
        self.display(
            f"{session_name(record)}  ·  Журнал USB",
            record_text(record) + "\n\n" + review,
            record,
        )

    def example(self):
        text = replay(
            ROOT / "qa" / SAMPLES[self.profile], profile=self.profile, example=True
        )
        self.display("Учебный пример  ·  " + self.name, text)

    def open_record(self):
        path = filedialog.askopenfilename(
            parent=self.app.root,
            title=f"{self.name} · Откройте record.json",
            filetypes=[("Запись OBD-II", "*.json")],
        )
        if path:
            self.display(
                "Запись из файла",
                replay(Path(path), profile=self.profile),
            )

    def help(self):
        self.display("Порядок проверки  ·  " + self.name, STEPS)

    def check(self):
        _, text = check_computer(self.app.root)
        try:
            package = version("pyserial")
        except PackageNotFoundError:
            package = "не найден"
        text += f"\n\nПакет pySerial — {package}. Для USB нужна версия 3.5."
        if package != "3.5":
            text += (
                "\nПросмотр учебных примеров и сохранённых записей доступен без него."
            )
        self.display("Проверка ПК", text)

    def edit_vehicle(self):
        current = vehicle(self.profile)
        win = _dialog(self.app.root, self.name + " · Карточка машины")
        label(
            win,
            "Неизвестные поля оставьте пустыми. Не вводите VIN и личные данные.",
            14,
            MUTED,
        ).pack(anchor="w", pady=(0, 8))
        entries = {
            k: _entry(win, title, current.get(k, "")) for k, title in FIELDS.items()
        }
        unsupported = tk.BooleanVar(master=win, value="unsupported_on" in current)
        tk.Checkbutton(
            win,
            variable=unsupported,
            bg=BG,
            fg=INK,
            activebackground=BG,
            font=font(14),
            text="По документации блок двигателя не поддерживает OBD-II",
        ).pack(anchor="w", pady=(6, 0))
        label(
            win,
            "Отсутствие ответа не подтверждает это ограничение."
            + ("  Отмечено " + current["unsupported_on"] if unsupported.get() else ""),
            13,
            MUTED,
        ).pack(anchor="w")

        def save():
            try:
                save_vehicle(
                    self.profile,
                    {k: e.get() for k, e in entries.items()},
                    unsupported=unsupported.get(),
                )
            except UsbError as exc:
                messagebox.showerror("Карточка машины", str(exc), parent=win)
                return
            win.destroy()
            self.refresh()
            self.app.notify(
                "Карточка сохранена локально. Сведения из неё не передаются в отчёт."
            )

        actions = row(win, pady=(12, 0))
        button(actions, "Отмена", win.destroy).pack(side="left")
        button(actions, "Сохранить", save, primary=True).pack(side="right")
        _center(win)

    def verify_record(self):
        if self.selected is not None:
            ReviewDialog(self, self.selected)

    def export(self):
        if self.selected is None:
            return
        folder = filedialog.askdirectory(
            parent=self.app.root,
            mustexist=True,
            title=session_name(self.selected) + " · Выберите папку для отчёта и записи",
        )
        if folder:
            number = self.selected["id"]
            message = export_session(self.selected["profile"], Path(folder), number)
            self.refresh(number)
            messagebox.showinfo("Garage Lab", message, parent=self.app.root)


class ReviewDialog:
    def __init__(self, page, record):
        self.page = page
        self.number = record["id"]
        self.profile = record["profile"]
        self.possible = eligible(record)
        self.previous = saved_review(record) or {}
        self.win = win = _dialog(
            page.app.root, f"{session_name(record)} · Сверка сеанса № {self.number}"
        )
        label(
            win,
            "Выберите адрес ЭБУ двигателя по проверенному прибору. Данные сверки вводятся вручную.",
            14,
            MUTED,
            wraplength=540,
        ).pack(anchor="w")
        self.instrument = _entry(
            win, "Прибор или программа", self.previous.get("instrument", "")
        )
        line = row(win, pady=(5, 0))
        label(line, "Адрес блока", 14, INK, width=28).pack(side="left")
        names = list(self.possible)
        self.address = combo(
            line,
            names,
            names.index(self.previous["address"]) if self.previous else 0,
            width=30,
            on_select=self.change_block,
        )
        self.address.pack(side="left", fill="x", expand=True)
        if not self.previous:
            self.address.set("")
        self.body = box(win)
        self.body.pack(fill="x")
        self.confirm = tk.BooleanVar(master=win)
        tk.Checkbutton(
            win,
            variable=self.confirm,
            bg=BG,
            fg=INK,
            activebackground=BG,
            font=font(14),
            text="Проверены эта машина и блок двигателя в сопоставимых условиях",
        ).pack(anchor="w", pady=(8, 0))
        actions = row(win, pady=(12, 0))
        button(actions, "Отмена", win.destroy).pack(side="left")
        button(actions, "Сохранить сверку", self.commit, primary=True).pack(
            side="right"
        )
        self.change_block()
        _center(win)

    def change_block(self, _=None):
        self.confirm.set(False)
        for widget in self.body.winfo_children():
            widget.destroy()
        address = self.address.get()
        if not address:
            label(
                self.body,
                "Выберите адрес. Garage Lab не определяет назначение блока автоматически.",
                14,
                MUTED,
            ).pack(anchor="w", pady=8)
            return
        values = self.possible[address]
        old = self.previous if self.previous.get("address") == address else {}
        self.queries = [q for q in LIVE if q in values]
        names = [
            f"{KEY_PIDS[LIVE[q]]} · {values[q]:.8g} {UNITS[LIVE[q]]}".replace(".", ",")
            for q in self.queries
        ]
        self.pid = combo(
            self.body,
            names,
            self.queries.index(old["pid"]) if old else 0,
            width=50,
            on_select=self.change_pid,
        )
        self.pid.pack(fill="x", pady=8)
        self.reference = _entry(
            self.body, "Показание прибора", old.get("reference", "")
        )
        self.tolerance = _entry(
            self.body, "Допуск в тех же единицах", old.get("tolerance", "0")
        )
        label(
            self.body,
            "Коды по прибору через пробел. Если группа пуста, напишите «нет».",
            14,
            TEAL,
            True,
        ).pack(anchor="w", pady=(10, 3))
        self.codes = {}
        for q, title in CODES.items():
            if q in values:
                self.codes[q] = _entry(
                    self.body, q + " · " + title, old.get("codes", {}).get(q, "")
                )
            else:
                label(
                    self.body,
                    q + " · " + title + " — Garage Lab не получил список",
                    14,
                    MUTED,
                ).pack(anchor="w")

    def change_pid(self, _):
        self.confirm.set(False)
        self.reference.delete(0, "end")
        self.tolerance.delete(0, "end")
        self.tolerance.insert(0, "0")

    def commit(self):
        if not self.address.get():
            messagebox.showerror(
                "Сверка", "Сначала выберите адрес блока.", parent=self.win
            )
            return
        if self.previous and not messagebox.askyesno(
            "Сверка",
            "Заменить сверку этого сеанса? После изменения сохраните отчёт заново.",
            parent=self.win,
            default="no",
        ):
            return
        try:
            _, summary = save_review(
                self.profile,
                self.number,
                address=self.address.get(),
                pid=self.queries[self.pid.current()],
                reference=self.reference.get(),
                tolerance=self.tolerance.get(),
                codes={q: w.get() for q, w in self.codes.items()},
                instrument=self.instrument.get(),
                confirmed=self.confirm.get(),
            )
        except UsbError as exc:
            messagebox.showerror("Сверка", str(exc), parent=self.win)
            return
        self.win.destroy()
        self.page.refresh(self.number)
        text_window(
            self.page.app.root,
            "Итог сверки",
            summary + "\n\nСохраните отчёт и запись выбранного сеанса.",
        )
