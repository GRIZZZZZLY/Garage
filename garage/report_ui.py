"""Выбор сеансов из библиотеки текущего профиля и просмотр сравнения."""

from pathlib import Path
from tkinter import filedialog

from .display import NAMES, SCENES
from .report import (
    AUDIENCES,
    change_text,
    compare_sessions,
    conclusion,
    delta,
    discussion,
    observe,
    response,
    result,
)
from .report_html import save_report
from .source import TIMES
from .widgets import (
    INK,
    LINE,
    MUTED,
    TEAL,
    WARN,
    box,
    button,
    combo,
    label,
    panel,
    row,
)
from .workshop import clock


class Reports:
    def __init__(self, app, parent):
        self.app = app
        self.car = app.car
        self.report = None
        self.audience = "owner"
        self.options = []
        self.selectors = []
        active = 0
        for trip in self.car.trips():
            if trip["id"] == app.trip.id:
                active = len(self.options)
            name = SCENES[trip["scenario"]]
            if trip["origin"] == "import":
                name = f"Импорт №{trip['id']} · {name} · {trip['filename']}"
            self.options.append((name, trip["id"], None))
        for s in self.car.snapshots():
            name = (
                f"Снимок №{s['id']} · {clock(s['seconds'])} · {SCENES[s['scenario']]}"
            )
            self.options.append((name, s["trip"], s["seconds"]))

        self.save = button(app.head, "Сохранить HTML", self.export, primary=True)
        self.save.pack(side="right")
        choose = panel(parent)
        controls = row(choose)
        swap = button(controls, "⇅  Поменять", self.swap)
        swap.pack(side="right", padx=(14, 0))
        pair = box(controls)
        pair.pack(side="left", fill="x", expand=True)
        names = [name for name, _, _ in self.options]
        # Первый сеанс — текущая позиция, второй выбирает сам пользователь.
        for n, title in enumerate(("А   Сначала", "Б   Затем")):
            line = row(pair, pady=(0, 7 if n == 0 else 0))
            label(line, title, 14, TEAL, True, width=12).pack(side="left")
            choice = combo(
                line,
                names,
                active if n == 0 else 0,
                23,
                lambda _, side=n: self.select(side),
            )
            moment = combo(
                line,
                [clock(t) for t in TIMES],
                TIMES.index(app.seconds),
                6,
                lambda _: self.refresh(),
            )
            moment.pack(side="right", padx=(8, 0))
            choice.pack(side="left", fill="x", expand=True)
            self.selectors.append((choice, moment))
        self.selectors[1][0].set("Выберите поездку или снимок")
        self.selectors[1][1].configure(state="disabled")
        swap.configure(state="disabled")
        self.swap_button = swap
        bar = row(parent, pady=(12, 10))
        self.buttons = {}
        for key, title in AUDIENCES.items():
            b = button(bar, title, lambda k=key: self.set_audience(k))
            b.unbind("<Enter>")
            b.unbind("<Leave>")
            b.pack(side="left", padx=(0, 7))
            self.buttons[key] = b
        label(bar, "Печать или PDF через браузер", 13, MUTED).pack(side="right")
        self.preview = box(parent)
        self.preview.pack(fill="x")
        self.set_audience("owner")

    def set_audience(self, audience):
        self.audience = audience
        for key, b in self.buttons.items():
            b.configure(
                state="disabled" if key == audience else "normal",
                disabledforeground="#ffffff",
                bg=TEAL if key == audience else "#e6eef1",
            )
        self.refresh()

    def select(self, side):
        choice, moment = self.selectors[side]
        _, trip_id, seconds = self.options[choice.current()]
        if seconds is None:
            seconds = self.car.trip(trip_id).record.selected_s
        moment.current(TIMES.index(seconds))
        moment.configure(state="readonly")
        self.refresh()

    def swap(self):
        for a, b in zip(*self.selectors):
            i, j = a.current(), b.current()
            a.current(j)
            b.current(i)
        self.refresh()

    def refresh(self):
        self.report = None
        self.save.configure(state="disabled")
        for child in self.preview.winfo_children():
            child.destroy()
        if self.selectors[1][0].current() < 0:
            intro = panel(self.preview)
            label(intro, "С чем сравнить выбранную отметку?", 18, INK, True).pack(
                anchor="w"
            )
            label(
                intro,
                "В строке Б выберите вторую запись этой машины. Время можно изменить для каждой строки.",
                14,
                MUTED,
                wraplength=620,
            ).pack(anchor="w", pady=(7, 12))
            label(
                intro,
                "Для примера сравните «Ожидающий код» и «Сохранённый код» на 05:00.",
                14,
                TEAL,
                True,
                wraplength=620,
            ).pack(anchor="w")
            return
        self.swap_button.configure(state="normal")
        selected = [
            (self.options[c.current()][1], TIMES[t.current()])
            for c, t in self.selectors
        ]
        if selected[0] == selected[1]:
            label(
                panel(self.preview),
                "Выберите другую поездку или другую отметку времени.",
                15,
                WARN,
                True,
            ).pack(anchor="w")
            return
        a, b = [observe(self.car.trip(trip), seconds) for trip, seconds in selected]
        self.report = compare_sessions(
            a,
            b,
            same_trip=selected[0][0] == selected[1][0],
            reminders=self.car.reminders(),
        )
        self.save.configure(state="normal")
        self.draw_result()

    def draw_result(self):
        report = self.report
        service = self.audience == "service"
        summary = panel(self.preview)
        if report.same_trip:
            label(summary, "Две отметки одной поездки", 13, MUTED, True).pack(
                anchor="w", pady=(0, 5)
            )
        label(
            summary,
            conclusion(report),
            16,
            WARN if report.unavailable else TEAL,
            True,
            wraplength=635,
        ).pack(anchor="w")
        for change in report.changes:
            label(
                summary,
                f"{change.code}    {change_text(change)}",
                15,
                INK,
                True,
                wraplength=635,
            ).pack(anchor="w", pady=(4, 0))
        grid = row(summary, pady=(10, 0))
        columns = (
            "Проверка",
            "А  ·  " + clock(report.before.frame.seconds),
            "Б  ·  " + clock(report.after.frame.seconds),
        )
        if not service:
            columns += ("Изменение",)
        for j, title in enumerate(columns):
            grid.columnconfigure(j, weight=1)
            label(grid, title, 13, MUTED, True).grid(
                row=0, column=j, sticky="w", pady=(0, 4)
            )
        for i, (a, b) in enumerate(
            zip(report.before.frame.readings, report.after.frame.readings)
        ):
            box(grid, LINE, height=1).grid(
                row=2 * i + 1, column=0, columnspan=len(columns), sticky="ew"
            )
            cells = [NAMES[a.q], result(a), result(b)]
            if service:
                cells[0] = f"{a.q}   {cells[0]}"
                for n, item in enumerate((a, b), 1):
                    cells[n] += f"\n{item.status} · {response(item)}"
            else:
                cells.append(delta(a, b) if i < 3 else "")
            for j, text in enumerate(cells):
                cell = label(grid, text, 14, INK, wraplength=187 if j else 204)
                if service and j:
                    cell.configure(font=("Consolas", -13))
                cell.grid(row=2 * i + 2, column=j, sticky="w", pady=4)
        if service:
            for side, obs in (("А", report.before), ("Б", report.after)):
                if obs.freeze:
                    label(
                        summary,
                        f"Учебный стоп-кадр {side} · {obs.freeze}",
                        14,
                        TEAL,
                        True,
                        wraplength=630,
                    ).pack(anchor="w", pady=(8, 0))
        details = panel(self.preview, pady=(10, 0))
        if report.unavailable:
            label(details, "Недоступные проверки", 14, WARN, True).pack(anchor="w")
            label(
                details, "   /   ".join(report.unavailable), 13, MUTED, wraplength=634
            ).pack(anchor="w", pady=(4, 10))
        label(details, "Что обсудить с мастером", 15, INK, True).pack(anchor="w")
        label(details, discussion(report), 14, MUTED, wraplength=634).pack(
            anchor="w", pady=(4, 10)
        )
        label(details, "Ближайшее обслуживание", 15, INK, True).pack(anchor="w")
        label(details, report.maintenance, 14, TEAL, wraplength=634).pack(
            anchor="w", pady=(4, 0)
        )

    def export(self):
        if self.report is None:
            return
        name = filedialog.asksaveasfilename(
            parent=self.app.root,
            defaultextension=".html",
            title="Сохранить отчёт",
            filetypes=[("Отчёт Garage Lab", "*.html")],
            confirmoverwrite=False,
            initialfile=f"Garage Lab-SIM-{self.car.profile}-{self.audience}.html",
        )
        if name:
            save_report(self.report, self.audience, Path(name))
            self.app.notify(
                "Отчёт сохранён. Откройте его в браузере для печати или сохранения в PDF."
            )
