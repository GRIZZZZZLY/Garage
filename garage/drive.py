"""Диагностика, мониторинг и работа с отметками одной поездки."""

import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

from .display import FAILURES, NAMES, SCENES, UNITS
from .elm_display import render_session
from .preflight import check_computer
from .virtual_elm import simulate
from .widgets import (
    INK,
    LINE,
    MUTED,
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
from .workshop import (
    clock,
    export_csv,
    export_trip,
    instruments,
    number,
    segments,
    series,
    summary,
)

METRICS = tuple(UNITS)
COLORS = (TEAL, "#b05a20", "#3267ac")


def plot(canvas, values, selected, color, small=False):
    canvas.delete("all")
    w, h = canvas.winfo_width(), canvas.winfo_height()
    if w < 10:
        return
    left, right, top, bottom = (
        (4, w - 4, 5, h - 5) if small else (56, w - 27, 15, h - 32)
    )
    parts = segments(values)
    if not parts:
        if not small:
            canvas.create_text(
                w / 2,
                h / 2,
                text="Нет показаний за эту поездку",
                font=font(15),
                fill=MUTED,
            )
        return
    stats = summary(values)
    low = min(0, stats.minimum)
    high = max(stats.maximum, low + 1)

    def x(i):
        return left + (right - left) * i / 60

    def y(v):
        return bottom - (v - low) / (high - low) * (bottom - top)

    if not small:
        for i in range(5):
            n = low + (high - low) * i / 4
            canvas.create_line(left, y(n), right, y(n), fill=LINE, dash=(3, 4))
            canvas.create_text(
                left - 9,
                y(n),
                text=number(round(n)),
                anchor="e",
                font=font(12),
                fill=MUTED,
            )
        for i in range(0, 61, 12):
            canvas.create_text(
                x(i), bottom + 18, text=clock(i * 10), font=font(12), fill=MUTED
            )
    for part in parts:
        points = [(x(i), y(v)) for i, v in part]
        if len(points) > 1:
            if not small:
                canvas.create_polygon(
                    [(points[0][0], bottom), *points, (points[-1][0], bottom)],
                    fill="#eff8f6",
                    outline="",
                )
            canvas.create_line(
                points, width=2 if small else 3, fill=color, joinstyle="round"
            )
        else:
            a, b = points[0]
            canvas.create_oval(a - 2, b - 2, a + 2, b + 2, fill=color, outline="")
    cursor = x(selected)
    if not small:
        canvas.create_line(cursor, top, cursor, bottom, fill=MUTED, dash=(3, 3))
    if values[selected] is not None:
        level = y(values[selected])
        r = 4 if small else 6
        canvas.create_oval(
            cursor - r,
            level - r,
            cursor + r,
            level + r,
            fill=color,
            outline=PAPER,
            width=2,
        )


class Drive:
    def __init__(self, app, parent):
        self.app = app
        self.record = app.trip.record
        self.data = [series(self.record, i) for i in range(3)]
        self.timer = None
        self.plots = []
        self.values = []
        self.lines = []
        bar = row(parent, pady=(0, 12))
        trips = app.car.trips()
        choices = [
            SCENES[t["scenario"]]
            if t["origin"] == "example"
            else f"Импорт {t['id']} · {t['filename']}"
            for t in trips
        ]
        index = next(i for i, t in enumerate(trips) if t["id"] == app.trip.id)
        self.trip_select = combo(
            bar, choices, index, 19, lambda i: app.choose(trips[i]["id"])
        )
        self.trip_select.pack(side="left", fill="x", expand=True)
        for suffix in ("CSV", "JSON"):
            button(bar, suffix, lambda s=suffix: self.export(s)).pack(
                side="right", padx=(6, 0)
            )
        button(bar, "Сохранить снимок", self.snapshot).pack(side="right", padx=(7, 0))
        self.history = tk.Menubutton(
            bar,
            bg="#e6eef1",
            fg=INK,
            text="Снимки",
            font=font(13, True),
            padx=14,
            pady=8,
            relief="flat",
            cursor="hand2",
            takefocus=True,
        )
        self.menu = tk.Menu(self.history, tearoff=False, font=font(14))
        self.history.config(menu=self.menu)
        self.history.pack(side="right", padx=(10, 0))
        self.refresh_history()

        if app.page == 0:
            self.cards(parent)
        else:
            self.graph(parent)
        self.player(parent)
        if app.page == 0:
            self.diagnostic(parent)
        else:
            self.instruments = label(panel(parent, pady=(10, 0)), "", 15, TEAL, True)
            self.instruments.pack(anchor="w")
        self.update()

    def refresh_history(self):
        self.snapshots = self.app.car.snapshots()
        self.menu.delete(0, "end")
        for i, s in enumerate(self.snapshots):
            date = datetime.fromisoformat(s["created"]).strftime("%d.%m.%Y %H:%M")
            self.menu.add_command(
                label=f"{clock(s['seconds'])}   ·   {SCENES[s['scenario']]}   ·   {NAMES[METRICS[s['metric']]]}   ·   {date}",
                command=lambda index=i: self.restore(index),
            )
        self.history.configure(
            text=f"Снимки ({len(self.snapshots)})  ▾",
            state="normal" if self.snapshots else "disabled",
        )

    def snapshot(self):
        self.pause()
        self.app.save(snapshot=True)
        self.refresh_history()
        self.app.notify("Снимок сохранён. Выберите его в списке «Снимки».")

    def restore(self, i):
        snap = self.snapshots[i]
        self.app.choose(snap["trip"], snap["seconds"], snap["metric"])

    def export(self, kind):
        self.pause()
        ext = kind.lower()
        name = filedialog.asksaveasfilename(
            parent=self.app.root,
            defaultextension="." + ext,
            confirmoverwrite=False,
            filetypes=[(kind, "*." + ext)],
            initialfile=f"Garage Lab-SIM-{self.record.profile}-{self.record.scenario}-{self.app.seconds}s.{ext}",
        )
        if name:
            if kind == "JSON":
                export_trip(
                    Path(name), self.record, self.app.seconds, self.app.trip.freeze
                )
            else:
                export_csv(Path(name), self.record)
            self.app.notify("Файл сохранён — " + Path(name).name)

    def cards(self, parent):
        area = row(parent)
        for i, q in enumerate(METRICS):
            area.columnconfigure(i, weight=1, uniform="cards")
            frame = box(
                area,
                PAPER,
                padx=15,
                pady=11,
                highlightthickness=1,
                highlightbackground=LINE,
                cursor="hand2",
            )
            frame.grid(column=i, row=0, sticky="nsew", padx=(0, 10 if i != 2 else 0))
            label(frame, NAMES[q], 14, MUTED, True).pack(anchor="w")
            v = label(frame, "", 26, INK, True)
            v.pack(anchor="w", pady=(3, 2))
            self.values.append(v)
            self.canvas(frame, i, 42, True)
            for w in [frame, *frame.winfo_children()]:
                w.bind("<Button-1>", lambda _, n=i: self.metric(n))

    def canvas(self, frame, i, height, small=False):
        c = tk.Canvas(frame, width=10, height=height, bg=PAPER, highlightthickness=0)
        c.pack(fill="x", pady=(3, 0))
        self.plots.append((c, i, small))
        c.bind("<Configure>", lambda _: self.redraw())
        if not small:

            def seek(event):
                self.pause()
                index = round(60 * (event.x - 56) / max(1, c.winfo_width() - 83))
                self.go(max(0, min(60, index)) * 10)

            c.configure(cursor="crosshair")
            c.bind("<Button-1>", seek)
            c.bind("<B1-Motion>", seek)

    def metric(self, n):
        self.app.metric = n
        self.app.navigate(1)

    def graph(self, parent):
        container = panel(parent)
        head = row(container)
        for i, q in enumerate(METRICS):
            button(
                head, NAMES[q], lambda n=i: self.metric(n), primary=i == self.app.metric
            ).pack(side="left", padx=(0, 6))
        self.metric_value = label(head, "", 20, TEAL, True)
        self.metric_value.pack(side="right")
        self.canvas(container, self.app.metric, 230)
        stats = summary(self.data[self.app.metric])
        line = row(container, pady=(10, 0))
        for i, (name, value) in enumerate(
            (
                ("Минимум", number(stats.minimum)),
                ("Среднее", number(stats.average)),
                ("Максимум", number(stats.maximum)),
                ("Есть данные", f"{stats.count} из 61"),
                ("Пропуски", stats.missing),
            )
        ):
            line.columnconfigure(i, weight=1, uniform="stat")
            label(line, name, 13, MUTED).grid(row=0, column=i, sticky="w")
            label(line, value, 17, INK, True).grid(row=1, column=i, sticky="w")
        self.settings = self.app.car.config().settings

    def player(self, parent):
        bar = panel(parent, pady=(10, 0))
        self.play = button(bar, "▶  Пуск", self.toggle, primary=True)
        self.play.pack(side="left")
        self.time = label(bar, "", 15, INK, True)
        self.time.pack(side="right", padx=(14, 0))
        self.slider = tk.Canvas(
            bar,
            width=10,
            height=26,
            bg=PAPER,
            highlightthickness=1,
            highlightbackground=PAPER,
            highlightcolor=TEAL,
            takefocus=True,
            cursor="hand2",
        )
        self.slider.pack(side="left", fill="x", expand=True, padx=(18, 0))
        self.slider.bind("<Configure>", lambda _: self.draw_slider())
        self.slider.bind("<Button-1>", self.seek)
        self.slider.bind("<B1-Motion>", self.seek)
        self.slider.bind("<Left>", lambda e: self.seek(e, -10))
        self.slider.bind("<Right>", lambda e: self.seek(e, 10))

    def seek(self, event, delta=0):
        self.pause()
        self.slider.focus_set()
        width = max(1, self.slider.winfo_width() - 22)
        target = (
            self.app.seconds + delta
            if delta
            else round((event.x - 10) / width * 60) * 10
        )
        self.go(max(0, min(600, target)))

    def draw_slider(self):
        bar = self.slider
        bar.delete("all")
        end = max(11, bar.winfo_width() - 12)
        x = 10 + (end - 10) * self.app.seconds / 600
        bar.create_line(10, 14, end, 14, width=5, fill=LINE, capstyle="round")
        bar.create_line(10, 14, x, 14, width=5, fill=TEAL, capstyle="round")
        bar.create_oval(x - 7, 7, x + 7, 21, fill=PAPER, outline=TEAL, width=3)

    def pause(self):
        if self.timer is not None:
            self.app.root.after_cancel(self.timer)
            self.timer = None
            self.play.config(text="▶  Пуск")

    def toggle(self):
        if self.timer is not None:
            self.pause()
            return
        if self.app.seconds == 600:
            self.go(0)
        self.play.config(text="Ⅱ  Пауза")
        self.timer = self.app.root.after(330, self.tick)

    def tick(self):
        self.go(min(self.app.seconds + 10, 600))
        if self.app.seconds == 600:
            self.pause()
        else:
            self.timer = self.app.root.after(330, self.tick)

    def go(self, seconds):
        if self.app.seconds != seconds:
            self.app.seconds = seconds
            self.draw_slider()
            self.update()

    def diagnostic(self, parent):
        area = panel(parent, pady=(10, 0))
        top = row(area)
        label(top, "Двигатель", 18, INK, True).pack(side="left")
        label(top, self.record.ecu, 13, MUTED).pack(side="left", padx=12)
        button(top, "Виртуальный ELM327", self.elm).pack(side="right")
        button(top, "Проверка ПК", self.check_pc).pack(side="right", padx=8)
        button(top, "USB ELM327", self.usb).pack(side="right")
        self.note = label(area, "", 14, TEAL, True, wraplength=665)
        self.note.pack(anchor="w", pady=(5, 10))
        grid = row(area)
        for j, (name, width) in enumerate(
            zip(
                ("Запрос", "Показатель", "Результат", "Ответ блока"),
                (70, 170, 165, 155),
            )
        ):
            grid.columnconfigure(j, weight=1, minsize=width)
            label(grid, name, 12, MUTED, True).grid(
                row=0, column=j, sticky="w", pady=(0, 6)
            )
        for i, reading in enumerate(self.record.frames[0].readings):
            box(grid, LINE, height=1).grid(
                row=i * 2 + 1, column=0, columnspan=4, sticky="ew"
            )
            cells = []
            for j, text in enumerate((reading.q, NAMES[reading.q], "", "")):
                cell = label(grid, text, 14, INK, j == 2)
                if j == 3:
                    cell.configure(font=("Consolas", -14), wraplength=195)
                cell.grid(row=i * 2 + 2, column=j, sticky="w", pady=6)
                cells.append(cell)
            self.lines.append(cells[2:])

    def usb(self):
        self.app.usb()

    def check_pc(self):
        self.pause()
        _, summary = check_computer(self.app.root)
        text_window(self.app.root, "Проверка ПК", summary)

    def elm(self):
        self.pause()
        session = simulate(self.record, self.app.seconds)
        text_window(
            self.app.root, "Виртуальный ELM327", render_session(session, trace=True)
        )

    def redraw(self):
        for canvas, i, small in self.plots:
            plot(canvas, self.data[i], self.app.seconds // 10, COLORS[i], small)

    def update(self):
        sec = self.app.seconds
        self.time.configure(text=clock(sec) + "  /  10:00")
        rows = self.record.at(sec).readings
        self.redraw()
        if self.app.page == 1:
            item = rows[self.app.metric]
            self.metric_value.config(text=number(item.value) + " " + UNITS[item.q])
            extras = instruments(self.record, sec, self.settings)
            self.instruments.config(
                text="      ·      ".join(extras)
                or "Дополнительные приборы можно включить в разделе «Конфигурация»."
            )
            return
        for v, r in zip(self.values, rows):
            v.config(text=number(r.value) + " " + UNITS[r.q])
        for (result, raw), item in zip(self.lines, rows):
            if item.status != "ok":
                value = FAILURES[item.status]
            elif item.q in UNITS:
                value = number(item.value) + " " + UNITS[item.q]
            else:
                value = ", ".join(item.value) or "Кодов нет"
            result.config(
                text=value,
                fg=WARN
                if item.status != "ok" or (item.q not in UNITS and item.value)
                else INK,
                wraplength=190,
            )
            raw.config(
                text=repr(item.raw) if item.status == "broken" else item.raw or "—"
            )
        codes = [code for r in rows[3:] for code in (r.value or ())]
        if all(r.status == "timeout" for r in rows):
            note = "Связь потеряна. На этой отметке блок не ответил."
        elif codes:
            note = "Коды двигателя — " + ", ".join(codes)
            from .codes import catalog

            book = catalog()
            for key in dict.fromkeys(codes):
                note += "  ·  " + book.resolve(key).title
            if book.warning:
                note += "  ·  " + book.warning
            freeze = self.app.trip.freeze
            if freeze and freeze["code"] in (rows[3].value or ()):
                note += f"\nУчебный стоп-кадр   ·   {freeze['rpm']} об/мин   ·   {freeze['coolant_c']} °C   ·   {freeze['speed_kmh']} км/ч"
        elif any(r.status != "ok" for r in rows):
            note = "Есть пропуски. Состояние каждого запроса показано в таблице."
        else:
            note = "Блок ответил на все шесть запросов. Кодов двигателя нет."
        self.note.config(
            text=note, fg=WARN if codes or any(r.status != "ok" for r in rows) else TEAL
        )
