"""Секундный демонстрационный ряд и просмотр сохранённых точек без подключения."""

import json
from PySide6 import QtCore as C, QtWidgets as W
import pyqtgraph as pg
from garage import series
from garage.usb import UsbError
from garage.json_file import read_json
from garage.workshop import clock
from .section import page, save_file, buttons, form, tabs
from .widgets import Action, Button, box, text, mark, tint
from .dialogs import select, paragraph, Dialog
from .design import column, row, label, CheckBox
from .overview import Panel
from .overview_data import METRICS, number
from .plots import Chart, Overlay, scale, tick_text


class Gauge(Action):
    def __init__(self, index, fn):
        self.i = index
        self.reading = None
        super().__init__("metric:" + str(index), METRICS[index][0], fn, 67)

    def draw(self, p, t, w, h):
        title, unit, icon = METRICS[self.i]
        color = t.colors[self.i % 4]
        box(
            p,
            self.rect(),
            12,
            tint(t.amber, 0.1) if self.isChecked() else t.soft,
            t.amber if self.isChecked() else t.stroke,
        )
        mark(p, icon, color, 13, 19, 16)
        text(p, 35, 19, title, t.sub, 12, limit=w - 42)
        value = (
            "Нет данных" if self.reading is None else number(self.reading) + " " + unit
        )
        text(p, 14, 46, value, t.text, 16, True, limit=w - 25)


def monitor(win):
    d = win.demo
    sid = d.session
    tl = win.lab.timelines.setdefault(sid, series.Timeline(span=120))
    rows = win.lab.samples.get(sid)
    if rows is None:
        rows = win.lab.samples[sid] = [
            tuple(d.sample(t, i) for i in range(8)) for t in range(601)
        ]
    available = {
        i: t[0] for i, t in enumerate(METRICS) if any(r[i] is not None for r in rows)
    }
    i = win.demo_metric
    if i not in available:
        i = win.demo_metric = next(iter(available))
    if tl.second == i:
        tl.second = None

    def reload():
        win.redraw(preserve=True)

    def metric(k):
        win.demo_metric = k
        reload()

    def flow():
        tl.flow()
        reload()

    compact = win.metrics.inner < 784 or win.height() < 650 or win.chart_only
    actions = (
        Button("flow", "К записи" if tl.live else "Поток 1 Гц", "pulse", flow),
        Button("snapshot", "Снимок", "clip", lambda: take(True)),
        Button("mark", "Заметил проблему", "flag", lambda: take(False), mode="prime"),
    )
    sub = d.name + " · Учебная поездка 10 минут · Шаг 1 с"
    root = page(win, "Мониторинг", sub, *(() if compact else actions))
    root.modern = True
    root.timeline = tl
    timer = root.timer = C.QTimer(root)
    gauges = {}
    if d.partial:
        from .dialogs import notice

        root.body.addWidget(
            notice(
                win.theme,
                "Связь прервалась. За пропущенные секунды нет показаний.",
                "amber",
                "info",
                50,
            )
        )
    if not compact:
        grid = W.QGridLayout()
        grid.setSpacing(16)
        for k in range(8):
            b = gauges[k] = Gauge(k, lambda k=k: metric(k))
            b.setEnabled(k in available)
            b.setCheckable(True)
            b.setChecked(k == i)
            grid.addWidget(b, k // 4, k % 4)
        root.body.addLayout(grid)
    area = Panel(win.metrics, None, name="firstPanel")
    if compact:
        primary = select(
            "primary",
            {k: f"{v}, {METRICS[k][1]}" for k, v in available.items()},
            i,
            "Показатель графика",
        )
        primary.setFixedHeight(35)
        primary.currentIndexChanged.connect(lambda: metric(primary.currentData()))
    else:
        primary = label(METRICS[i][0] + ", " + METRICS[i][1], "heading")
    current = label("", "badge")
    current.setObjectName("currentValue")
    head = (
        row(primary, current) if win.metrics.inner >= 450 else column(primary, current)
    )
    area.body.addLayout(head)
    root.body.setSpacing(14)
    root.body.addWidget(area)
    body = area.body
    scale_tabs = tabs(
        win,
        *[
            Button(
                "zoom:" + str(m),
                str(m) + " мин",
                "",
                lambda m=m: zoom(m),
                mode="plain" if m * 60 == tl.span else "ghost",
                width=w,
                height=37,
            )
            for m, w in ((1, 63), (2, 66), (10, 73))
        ],
    )
    if win.metrics.inner >= 635:
        head.addWidget(scale_tabs)
    else:
        body.addWidget(scale_tabs)
    pad = 12 if compact else win.metrics.pad
    body.setContentsMargins(pad, 8, pad, pad)
    body.setSpacing(6)
    stat = paragraph("", height=28)
    second = select(
        "second",
        {-1: "+ Второй график", **{k: v for k, v in available.items() if k != i}},
        tl.second if tl.second is not None else -1,
        "Второй график",
    )
    second.setMinimumWidth(190)
    second.setFixedHeight(32)
    second.setMaximumWidth(195)
    stat.setMinimumHeight(44 if tl.second is not None else 24)

    def overlay():
        tl.second = second.currentData() if second.currentIndex() > 0 else None
        reload()

    second.currentIndexChanged.connect(overlay)

    def baseline(state):
        win.timeline_zero = state
        win.settings.setValue("fromZero", state)
        update()

    def enlarge():
        win.chart_only = not win.chart_only
        reload()
        win.scroll.verticalScrollBar().setValue(0)

    zero = CheckBox("Включить ноль")
    zero.setObjectName("includeZero")
    zero.setChecked(win.timeline_zero)
    zero.toggled.connect(baseline)
    expand = Button(
        "enlarge",
        "Свернуть" if win.chart_only else "Развернуть",
        "chart",
        enlarge,
        height=34,
    )

    charts = []
    combined = tl.second is not None and win.metrics.inner >= 780
    for metric_id in (i, None if combined else tl.second):
        if metric_id is None:
            continue
        chart = Chart(
            win.theme,
            [r[metric_id] if t <= tl.limit else None for t, r in enumerate(rows)],
            metric_id,
            step=1,
            compact=compact and not win.chart_only,
            smooth=win.smooth,
        )
        chart.setObjectName("plot" if not charts else "overlay")
        chart.setAccessibleName(
            METRICS[metric_id][0]
            + ", "
            + METRICS[metric_id][1]
            + " по времени от начала поездки"
        )
        chart.setFixedHeight(
            max(254, win.height() - 380)
            if win.chart_only
            else (181 if compact else 248)
        )
        chart.seek.connect(lambda t: seek(t))
        charts.append(chart)
        body.addWidget(chart)
    root.chart = charts[0]
    if combined:
        root.overlay = Overlay(
            root.chart,
            tl.second,
            [r[tl.second] if t <= tl.limit else None for t, r in enumerate(rows)],
        )
    slider = W.QSlider(C.Qt.Horizontal)
    slider.setObjectName("seek")
    slider.setRange(0, 600)
    slider.setAccessibleName("Время в секундах")
    slider.valueChanged.connect(lambda t: seek(t))
    root.caption = label("", "muted", True)
    play = Button(
        "play", "Пуск", "play", lambda: toggle(), mode="prime", height=36, width=105
    )
    speed = select("speed", {k: f"×{k}" for k in (1, 2, 5, 10)}, tl.speed, "Скорость")
    speed.setEnabled(not tl.live)
    speed.currentIndexChanged.connect(lambda: change_speed(speed.currentData()))
    restart = Button(
        "restart", "Сначала", "reset", lambda: seek(0), mode="ghost", height=36
    )
    if win.metrics.inner < 620:
        body.addLayout(row(play, root.caption))
        body.addWidget(slider)
        body.addLayout(row(speed, restart))
    else:
        body.addLayout(row(play, root.caption, slider, speed, restart))
    body.addLayout(buttons(win, second, zero, None, expand, limit=565))
    body.addWidget(stat)
    if compact:
        body.addLayout(buttons(win, *actions, limit=505))
    root.locked = paragraph("Перемотка отключена во время записи или потока", height=22)
    body.addWidget(root.locked)
    record = Button(
        "record",
        "Завершить запись" if tl.start is not None else "Начать запись",
        "stop" if tl.start is not None else "clip",
        lambda: recording(),
    )

    def export(fmt, clip=None):
        doc = series.series_doc(rows, clip, tl.limit)
        save_file(win, "Garage." + fmt, lambda p: series.save(p, doc))

    body.addSpacing(13)
    body.addLayout(
        buttons(
            win,
            record,
            None,
            *[
                Button("saveTrip:" + fmt, fmt.upper(), "save", lambda f=fmt: export(f))
                for fmt in ("csv", "json")
            ],
        )
    )

    def update():
        pos = tl.position
        slider.blockSignals(True)
        slider.setValue(pos)
        slider.blockSignals(False)
        locked = tl.start is not None or tl.live
        root.locked.setVisible(locked)
        slider.setDisabled(locked)
        restart.setDisabled(locked)
        for k, b in gauges.items():
            b.reading = rows[pos][k]
            title, unit, _ = METRICS[k]
            value = (
                "нет данных" if b.reading is None else number(b.reading) + " " + unit
            )
            b.setAccessibleName(f"{title} · {value}")
            b.update()
        reading = rows[pos][i]
        current.setText(
            "Нет данных" if reading is None else number(reading) + " " + METRICS[i][1]
        )
        left = max(0, min(600 - tl.span, pos - tl.span // 2))
        summaries = []
        for c in charts:
            k = c.metric_index
            if tl.live and c.samples[pos] != rows[pos][k]:
                c.samples[pos] = rows[pos][k]
                if pos % 10 == 0:
                    c.values[pos // 10] = c.samples[pos]
                if c.empty is not None:
                    c.empty.hide()
                c.draw_series(c.smooth)
            window = c.samples[left : min(tl.limit, left + tl.span) + 1]
            *nums, gap = series.stats(window)
            if nums[0] is not None:
                c.ticks = scale(
                    [nums[0], nums[2]],
                    win.timeline_zero,
                    divisions=3 if c.height() < 200 else 4,
                )
                c.getPlotItem().setYRange(c.ticks[0], c.ticks[-1], padding=0.055)
                c.getAxis("left").setTicks([[(v, tick_text(v)) for v in c.ticks]])
            c.set_span(left, left + tl.span)
            c.select(pos)
            values = ["—" if v is None else number(round(v, 2)) for v in nums]
            summaries.append(
                (
                    f"{METRICS[k][0]} · {tick_text(rows[pos][k]) if rows[pos][k] is not None else '—'} {METRICS[k][1]} · "
                    if k != i
                    else ""
                )
                + f"Мин. {values[0]} · Сред. {values[1]} · Макс. {values[2]} {METRICS[k][1]} · Пропусков {gap}"
            )
        if combined:
            k = tl.second
            root.overlay.samples[pos] = rows[pos][k]
            right = min(tl.limit, left + tl.span)
            root.overlay.update(left, right, pos, win.timeline_zero)
            *numbers, gaps = series.stats(root.overlay.samples[left : right + 1])

            def display(v):
                return "—" if v is None else number(round(v, 2))

            summaries.append(
                f"Справа · {METRICS[k][0]} · {display(rows[pos][k])} {METRICS[k][1]} · Мин. {display(numbers[0])} · Сред. {display(numbers[1])} · Макс. {display(numbers[2])} · Пропусков {gaps}"
            )
        stat.setText("\n".join(summaries))
        root.caption.setText(
            clock(pos) + " / 10:00" + (" · Нет данных" if rows[pos][i] is None else "")
        )
        play.setText("Пауза" if timer.isActive() else "Пуск")
        play.setAccessibleName(play.text())
        play.symbol = "pause" if timer.isActive() else "play"
        play.update()

    def zoom(m):
        tl.span = m * 60
        reload()

    def seek(t):
        try:
            tl.seek(t)
        except UsbError as exc:
            win.notify(str(exc))
        update()

    def tick():
        if win.sheet:
            return
        tl.advance()
        if tl.position == 600:
            timer.stop()
            reload()
        else:
            update()

    def change_speed(k):
        tl.speed = k
        timer.setInterval(1000 // k)

    def toggle():
        if timer.isActive():
            timer.stop()
            tl.running = False
        else:
            if tl.position >= 600:
                if tl.live:
                    return
                tl.seek(0)
            tl.running = True
            timer.start(1000 // tl.speed)
        update()

    def recording():
        if tl.start is None:
            if tl.position >= 600:
                win.notify("Выберите начало отрезка до конца записи.")
                return
            tl.start = tl.position
            tl.running = True
            timer.start(1000 // tl.speed)
            record.setText("Завершить запись")
            update()
        else:
            tl.finish()
            timer.stop()
            reload()

    def take(snapshot):
        tl.running = False
        timer.stop()
        update()
        if snapshot:
            tl.mark(point=True)
            reload()
            return
        note = W.QPlainTextEdit()
        note.setTabChangesFocus(True)
        note.setAccessibleName("Описание события")
        note.setObjectName("note")
        note.setFixedHeight(98)

        def save():
            tl.mark(note.toPlainText())
            return reload

        form(
            win,
            "Заметил проблему",
            column(
                paragraph(
                    "Момент "
                    + clock(tl.position)
                    + " · до 30 с до и после. В потоке продолжите воспроизведение, чтобы накопить точки."
                ),
                note,
            ),
            save,
            358,
            "Сохранить событие",
            width=195,
        )

    def open_clip(c):
        tl.running = False
        timer.stop()
        dlg = Dialog(win, c.kind)

        def jump():
            tl.finish()
            tl.live = False
            tl.limit = 600
            tl.position = c.at
            reload()

        def erase():
            def delete():
                tl.clips.remove(c)
                reload()

            win.show_sheet(
                "Удалить запись?",
                "Удалится только этот фрагмент.",
                ("eraseYes", "Удалить", delete),
            )

        data = "\n".join(
            f"{n} · {number(v)} {u}"
            for (n, u, _), v in zip(METRICS, rows[c.at])
            if v is not None
        )
        dlg.present(
            column(
                paragraph(
                    clock(c.start)
                    + " – "
                    + clock(c.end)
                    + " · "
                    + c.text
                    + "\n"
                    + (data or "Нет данных"),
                    height=120,
                ),
                dlg.action("jump", "На график", "chart", jump),
                row(
                    *[
                        dlg.action(fmt, fmt.upper(), "save", lambda f=fmt: export(f, c))
                        for fmt in ("csv", "json")
                    ]
                ),
                dlg.action("eraseClip", "Удалить", "trash", erase),
            ),
            540,
        )

    for k, c in enumerate(tl.clips):
        root.body.addWidget(
            Button(
                "clip:" + str(k),
                c.kind + " · " + clock(c.start) + " – " + clock(c.end),
                "clip",
                lambda c=c: open_clip(c),
                width=min(320, win.metrics.inner),
            )
        )
    root.body.addWidget(
        Button(
            "importSeries", "Открыть серию JSON", "folder", lambda: import_series(win)
        )
    )
    root.body.addStretch()
    timer.timeout.connect(tick)
    update()
    if tl.running and tl.position < 600:
        timer.start(1000 // tl.speed)
        update()
    return root


def import_series(win):
    path = W.QFileDialog.getOpenFileName(win, "Открыть серию", "", "JSON (*.json)")[0]
    if not path:
        return
    try:
        from pathlib import Path

        doc = read_json(Path(path), max_bytes=6_000_000)
        if doc.get("format") == "garage.trace.v1":
            view_trace(win, doc, "Из файла · источник USB со слов автора")
            return
        series.validate(doc)
        values = {i: [(p[0], p[i + 1]) for p in doc["points"]] for i in range(8)}
        view_points(win, {"Учебный файл": values}, doc["note"])
    except (UsbError, ValueError, OSError):
        win.notify("Не удалось открыть серию. Проверьте тип и содержимое файла.")


def trace(win, record):
    try:
        data = json.loads(record["details"])
        doc = series.trace_document(
            record["protocol"], data["trace"], data.get("marks", [])
        )
        view_trace(win, doc, "Запись USB · № " + str(record["id"]))
    except (ValueError, TypeError, KeyError, UsbError):
        win.notify("Не удалось проверить показания записи.")


def view_trace(win, doc, caption):
    series.check_trace(doc)
    groups = {}
    for p in doc["points"]:
        for address in p["values"]:
            i = series.PIDS.index(p["pid"])
            if i not in groups.setdefault(address, {}):
                groups[address][i] = series.measured(
                    doc["points"], doc["protocol"], address, p["pid"]
                )
    view_points(win, groups, caption, doc)


def view_points(win, groups, caption, doc=None):
    dlg = Dialog(win, "Сохранённые показания", wide=True)
    keys = {
        (a, i): points
        for a, cols in groups.items()
        for i, points in cols.items()
        if points
    }
    options = {n: a + " · " + series.NAMES[i] for n, (a, i) in enumerate(keys)}
    choice = select("channel", options, 0, "Адрес и параметр")
    plot = pg.PlotWidget(background=win.theme.card)
    plot.setMinimumHeight(276)
    plot.getPlotItem().setMenuEnabled(False)
    summary = paragraph("", height=40)
    marks = select(
        "ranges",
        {
            -1: "Вся запись",
            **{
                i: f"Метка {t:.2f} с · до 30 с с каждой стороны"
                for i, t in enumerate(doc["marks"] if doc else [])
            },
        },
        -1,
        "Диапазон",
    )

    def show():
        a, i = list(keys)[choice.currentIndex()]
        pts = keys[a, i]
        if marks.currentData() >= 0:
            at = doc["marks"][marks.currentData()]
            pts = [p for p in pts if abs(p[0] - at) <= 30]
        plot.clear()
        plot.setLabel("bottom", "Секунды от начала записи")
        plot.setLabel("left", series.NAMES[i], units=series.UNITS[i])
        plot.plot(
            [t for t, v in pts],
            [float("nan") if v is None else v for t, v in pts],
            connect="finite",
            symbol="o",
            symbolSize=4,
            pen=win.theme.amber,
            antialias=True,
        )
        hz = series.rate(pts)
        *values, missing = series.stats([v for _, v in pts])
        summary.setText(
            ("Частота %.2f Гц" % hz if hz else "Частота неизвестна")
            + f" · Пропусков {missing} · "
            + " / ".join("—" if v is None else number(round(v, 2)) for v in values)
        )

    choice.currentIndexChanged.connect(show)
    show()
    stack = column(paragraph(caption), choice, plot, summary)
    if doc:

        def save(fmt):
            try:
                part = (
                    doc
                    if marks.currentData() < 0
                    else series.cut(doc, doc["marks"][marks.currentData()])
                )
            except UsbError as exc:
                summary.setText(str(exc))
                return
            save_file(win, "Показания." + fmt, lambda p: series.save_trace(p, part))

        marks.currentIndexChanged.connect(show)
        stack.addWidget(marks)
        stack.addLayout(
            row(
                paragraph("Все параметры за выбранное время"),
                *[
                    Button("save:" + fmt, fmt.upper(), "save", lambda f=fmt: save(f))
                    for fmt in ("csv", "json")
                ],
            )
        )
    dlg.present(stack, 655 if doc else 540)
