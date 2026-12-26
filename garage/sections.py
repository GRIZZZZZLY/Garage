"""Учебный журнал работ, настройки и просмотр виртуальных блоков."""

import tkinter as tk
from dataclasses import asdict, replace
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import PROFILES
from .config import PARAMETERS, Settings, compare
from .config_source import load_config
from .library import ROOT
from .widgets import (
    INK,
    MUTED,
    PAPER,
    TEAL,
    WARN,
    button,
    combo,
    font,
    label,
    panel,
    row,
    table,
    text_window,
)
from .workshop import (
    WORK_TYPES,
    Work,
    initial,
    instruments,
    modules,
    number,
    save_json,
    setting,
)


def service(app, parent):
    form = panel(parent)
    label(form, "Новая работа", 18, INK, True).pack(anchor="w")
    label(
        form,
        "Укажите свой интервал. Это учебный пример без регламента производителя.",
        14,
        MUTED,
    ).pack(anchor="w", pady=(4, 13))
    fields = row(form)
    kind = combo(fields, WORK_TYPES, width=22)
    day = ttk.Entry(fields, width=11, font=font())
    day.insert(0, date.today().isoformat())
    km = ttk.Entry(fields, width=9, font=font())
    interval = ttk.Entry(fields, width=9, font=font())
    for i, (name, control) in enumerate(
        (
            ("Вид работы", kind),
            ("Дата", day),
            ("Пробег, км", km),
            ("Интервал, км", interval),
        )
    ):
        fields.columnconfigure(i, weight=1)
        label(fields, name, 13, MUTED, True).grid(
            row=0, column=i, sticky="w", pady=(0, 6)
        )
        control.grid(row=1, column=i, sticky="ew", padx=(0, 9))

    def submit():
        values = [e.get().replace(" ", "") for e in (km, interval)]
        if not all(v.isdecimal() and len(v) <= 7 for v in values):
            raise ValueError("Введите пробег и интервал целыми числами в километрах.")
        work = Work(kind.get(), day.get().strip(), int(values[0]), int(values[1]))
        app.car.add_work(work)
        app.draw()
        app.notify(f"Работа добавлена. Следующая отметка — {number(work.next_km)} км.")

    button(fields, "Добавить", submit, primary=True).grid(row=1, column=4)
    remind = panel(parent, pady=(12, 0))
    label(remind, "Следующие отметки", 17, INK, True).pack(anchor="w")
    reminders = app.car.reminders()
    if not reminders:
        label(
            remind,
            "Здесь появятся напоминания по последней работе каждого вида.",
            14,
            MUTED,
        ).pack(anchor="w", pady=(6, 0))
    for title, due in reminders.items():
        line = row(remind, pady=(6, 0))
        label(line, title).pack(side="left")
        label(line, number(due) + " км", 16, TEAL, True).pack(side="right")

    journal = panel(parent, pady=(12, 0))
    head = row(journal, pady=(0, 9))
    label(head, "Журнал работ", 17, INK, True).pack(side="left")
    entries = table(
        journal,
        [
            ("Дата", 96),
            ("Вид работы", 206),
            ("Пробег, км", 95),
            ("Интервал, км", 110),
            ("Далее, км", 104),
        ],
        6,
    )
    for job, work in app.car.works():
        entries.insert(
            "",
            "end",
            iid=str(job),
            values=(
                work.day,
                work.kind,
                number(work.km),
                number(work.interval),
                number(work.next_km),
            ),
        )

    def remove():
        selected = entries.selection()
        if not selected:
            raise ValueError("Выберите запись в журнале.")
        day, title, *_ = entries.item(selected[0], "values")
        if messagebox.askyesno(
            "Удалить учебную запись?",
            f"{title} · {day}\n{PROFILES[app.car.profile]}",
            parent=app.root,
            default="no",
        ):
            app.car.remove_work(int(selected[0]))
            app.draw()
            app.notify("Запись удалена. Напоминания пересчитаны.")

    button(head, "Удалить выбранную", remove, danger=True).pack(side="right")


def changes_text(comparison):
    return "\n".join(
        f"{c.parameter.label}    {setting(c.before, c.parameter.unit)}  →  {setting(c.after, c.parameter.unit)}"
        for c in comparison.changes
    )


def stamp(iso):
    return datetime.fromisoformat(iso).strftime("%d.%m.%Y  %H:%M:%S")


def configuration(app, parent):
    car = app.car
    current = car.config()
    settings = app.drafts.get(car.profile, current.settings)
    fields = panel(parent)
    head = row(fields, pady=(0, 12))
    label(head, "Настройки симулятора", 18, INK, True).pack(side="left")
    label(head, "Изменения требуют подтверждения", 13, MUTED).pack(side="right")
    main = row(fields)
    form = tk.Frame(main, bg=PAPER)
    form.pack(side="left", anchor="nw")
    preview = tk.Frame(main, bg="#edf7f4", padx=15, pady=12)
    preview.pack(side="left", expand=True, fill="both", padx=(21, 0))
    label(preview, "Предпросмотр", 16, TEAL, True).pack(anchor="w")
    difference = label(preview, "", 14, INK, wraplength=365)
    difference.pack(anchor="w", pady=(8, 5))
    extras = label(preview, "", 13, MUTED, wraplength=360)
    extras.pack(side="bottom", anchor="w")
    controls = {}

    def draft():
        return replace(
            current,
            settings=Settings(
                **{
                    p.key: int(controls[p.key].get())
                    if p.choices
                    else controls[p.key].get() == "Вкл"
                    for p in PARAMETERS
                }
            ),
        )

    def refresh(*_):
        new = draft()
        diff = compare(current, new)
        if diff.changes:
            app.drafts[car.profile] = new.settings
        else:
            app.drafts.pop(car.profile, None)
        difference.configure(
            text=changes_text(diff) or "Совпадает с текущей конфигурацией."
        )
        readings = instruments(app.trip.record, app.seconds, new.settings)
        extras.configure(
            text="  ·  ".join(readings) or "Дополнительные приборы выключены."
        )

    for i, p in enumerate(PARAMETERS):
        label(form, p.label + (", " + p.unit if p.unit else ""), 14).grid(
            row=i, column=0, sticky="w", padx=(0, 14), pady=3
        )
        v = getattr(settings, p.key)
        choices = p.choices or ("Выкл", "Вкл")
        field = combo(
            form,
            choices,
            choices.index(v) if p.choices else int(v),
            width=8,
            on_select=refresh,
        )
        field.grid(row=i, column=1, pady=3)
        controls[p.key] = field
    refresh()

    def confirm(target, action):
        diff = compare(current, target)
        if not diff.changes:
            app.notify("Эти настройки уже применены.")
            return
        text = f"{PROFILES[car.profile]} · Симулятор\n\n{changes_text(diff)}\n\nПрименить к учебному профилю?"
        if messagebox.askyesno(
            "Подтверждение изменений", text, parent=app.root, default="no"
        ):
            car.apply(target, action, expected=current)
            app.drafts.pop(car.profile, None)
            app.draw()
            app.notify(action + ". Карточки блоков обновлены.")

    def previous():
        target = car.config(previous=True)
        if target is None:
            raise ValueError("Предыдущей версии пока нет.")
        confirm(target, "Возвращена предыдущая версия")

    def cancel():
        app.drafts.pop(car.profile, None)
        app.draw()

    actions = row(fields, pady=(14, 0))
    for text, fn in (
        ("Применить", lambda: confirm(draft(), "Изменения применены")),
        ("Отменить", cancel),
        (
            "Исходные настройки",
            lambda: confirm(initial(car.profile), "Восстановлены исходные настройки"),
        ),
        ("Вернуть предыдущую", previous),
    ):
        button(actions, text, fn, primary=text == "Применить").pack(
            side="left", padx=(0, 7)
        )

    storage = panel(parent, pady=(12, 0))
    label(storage, "Копии настроек", 17, INK, True).pack(anchor="w")
    label(
        storage,
        "Копия содержит пять применённых настроек. Черновик в неё не входит.",
        13,
        MUTED,
    ).pack(anchor="w", pady=(4, 10))
    saved = car.backups()
    line = row(storage, pady=(0, 10))
    copies = combo(
        line, [f"№{r['id']}  ·  {stamp(r['created'])}" for r in saved], width=26
    )
    copies.pack(side="left")
    if not saved:
        copies.set("Пока нет копий")

    def restore():
        if copies.current() < 0:
            raise ValueError("Сначала сохраните копию настроек.")
        confirm(car.copy(saved[copies.current()]["id"]), "Восстановлена копия")

    def backup():
        car.backup()
        app.draw()
        app.notify("Сохранена копия применённых настроек.")

    def load():
        name = filedialog.askopenfilename(
            parent=app.root,
            initialdir=ROOT / "config-examples",
            filetypes=[("Настройки", "*.json")],
        )
        if name:
            confirm(load_config(Path(name)), "Загружена копия из файла")

    def export():
        name = filedialog.asksaveasfilename(
            parent=app.root,
            defaultextension=".json",
            confirmoverwrite=False,
            initialfile=f"Garage Lab-SIM-{car.profile}-config.json",
            filetypes=[("Настройки", "*.json")],
        )
        if name:
            save_json(Path(name), asdict(current))
            app.notify("Сохранена копия настроек в JSON.")

    def history():
        items = car.events()
        text = "\n\n".join(
            f"{stamp(t)}    {action}\n{changes_text(diff)}" for t, action, diff in items
        )
        text_window(
            app.root,
            "Журнал изменений",
            f"{PROFILES[car.profile]} · Симулятор\n\n"
            + (text or "Изменений пока нет."),
        )

    button(line, "Восстановить", restore).pack(side="left", padx=8)
    button(line, "Сохранить копию", backup).pack(side="left")
    files = row(storage)
    button(files, "Загрузить JSON", load).pack(side="left")
    button(files, "Сохранить JSON", export).pack(side="left", padx=8)
    button(files, "Журнал изменений", history).pack(side="right")


def firmware(app, parent):
    label(parent, "Сведения о трёх виртуальных блоках", 16, INK, True).pack(anchor="w")
    label(
        parent,
        "Доступен только просмотр. Изменение настроек не меняет версию программы блока.",
        14,
        MUTED,
    ).pack(anchor="w", pady=(4, 12))
    for name, identifier, version, detail in modules(app.car.config()):
        card = panel(parent, pady=(0, 11))
        head = row(card)
        label(head, name, 18, INK, True).pack(side="left")
        label(head, "Версия " + version, 14, TEAL, True).pack(side="right")
        label(card, identifier, 14, TEAL, True).pack(anchor="w", pady=(4, 10))
        label(card, detail, 14, MUTED, wraplength=635).pack(anchor="w")
    label(parent, "Все идентификаторы и версии вымышлены.", 13, WARN).pack(anchor="w")
