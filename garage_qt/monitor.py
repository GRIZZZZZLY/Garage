"""Секундный демонстрационный ряд и просмотр сохранённых точек без подключения."""

import json
from PySide6 import QtCore as C, QtWidgets as W
from PySide6.QtCore import QElapsedTimer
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
        account()
        timer.stop()
        tl.flow()
        reload()

    compact = win.metrics.inner < 784 or win.height() < 650 or win.chart_only
    actions = (
        Button("flow", "К записи" if tl.live else "Поток 1 Гц", "pulse", flow),
        Button("snapshot", "Снимок", "clip", lambda: take(True)),
        Button("mark", "Заметил проблему", "flag", lambda: take(False), mode="prime"),
    )
    sub = d.name + " · Учебная поездка 10 мин · Шаг 1 с"
    content = page(win, "Мониторинг", sub, *(() if compact else actions))
    root = W.QWidget()
    root.setStyleSheet(content.styleSheet())
    root.body = content.body
    root.session_id = sid
    view = root.chart_view = W.QScrollArea()
    view.setFrameShape(W.QFrame.NoFrame)
    view.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Ignored)
    view.setWidgetResizable(True)
    view.setWidget(content)
    root.modern = True
    root.timeline = tl
    timer = root.timer = C.QTimer(root)
    timer.setTimerType(C.Qt.PreciseTimer)
    elapsed = QElapsedTimer()
    elapsed.start()
    last_ms = 0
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
    current = label("", "currentValue")
    current.setStyleSheet(f"font-size:14px; font-weight:700; color:{win.theme.amber}")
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
        new = win.active
        top = new.chart.mapTo(new.chart_view.widget(), C.QPoint()).y()
        new.chart_view.verticalScrollBar().setValue(
            max(0, top - 8) if win.chart_only else 0
        )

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
            max(254, win.height() - (295 if win.metrics.mobile else 210))
            if win.chart_only
            else (181 if compact else 248)
        )
        chart.seek.connect(lambda t: seek(t))
        chart.hovered.connect(lambda sec: hover(sec))
        chart.interval.connect(lambda a, b: select_interval(a, b))
        charts.append(chart)
        body.addWidget(chart)
    root.chart = charts[0]
    codes = ", ".join(dict.fromkeys(issue.code for issue in d.issues))
    if codes and not d.partial:
        root.code_line = pg.InfiniteLine(
            pos=300,
            angle=90,
            pen=pg.mkPen(win.theme.amber, width=1, style=C.Qt.DotLine),
            label="Снимок",
            labelOpts={"position": 0.88, "color": win.theme.amber},
        )
        root.chart.getPlotItem().addItem(root.code_line, ignoreBounds=True)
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
    root.caption.setAccessibleName("Время воспроизведения")
    play = Button(
        "play", "Пуск", "play", lambda: toggle(), mode="prime", height=36, width=105
    )
    speed = select("speed", {k: f"×{k}" for k in (1, 2, 5, 10)}, tl.speed, "Скорость")
    speed.setEnabled(not tl.live)
    speed.currentIndexChanged.connect(lambda: change_speed(speed.currentData()))
    restart = Button(
        "restart", "Сначала", "reset", lambda: seek(0), mode="ghost", height=36
    )
    dock = W.QFrame()
    dock.setObjectName("playback")
    dock.setStyleSheet(
        f"QFrame#playback{{background:{win.theme.card}; border-top:1px solid {win.theme.rule};}}"
    )
    controls = column(gap=4)
    dock.setLayout(controls)
    controls.setContentsMargins(win.metrics.gutter, 7, win.metrics.gutter, 7)
    if win.metrics.inner < 510:
        controls.addLayout(row(play, root.caption, speed, gap=4))
        controls.addWidget(slider)
        controls.addLayout(row(restart, None, expand, gap=4))
    elif win.metrics.inner < 760:
        controls.addLayout(row(play, root.caption, slider))
        controls.addLayout(row(speed, restart, expand))
    else:
        controls.addLayout(row(play, root.caption, (slider, 1), speed, restart, expand))
    root.setLayout(column((view, 1), dock, gap=0))
    interval = Button(
        "interval", "Начало участка", "", lambda: choose_range(), height=34, width=168
    )
    interval.setToolTip(
        "Выберите начало и конец ползунком или тяните мышью с зажатой Shift"
    )
    body.addLayout(buttons(win, second, zero, None, interval, limit=586))
    stat.setObjectName("statistics")
    body.addWidget(stat)
    if hasattr(root, "code_line"):
        root.code_info = paragraph(
            f"Снимок в 05:00 · {codes}. Время появления кодов неизвестно."
        )
        body.addWidget(root.code_info)
    if compact:
        body.addLayout(buttons(win, *actions, limit=505))
    root.locked = paragraph("Перемотка отключена во время записи или потока", height=22)
    body.addWidget(root.locked)
    record = Button(
        "record",
        "Завершить запись" if tl.start is not None else "Начать запись",
        "stop" if tl.start is not None else "clip",
        lambda: recording(),
        width=202,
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

    def hover(sec):
        for chart in charts:
            if 0 <= sec <= tl.limit:
                extra = ""
                if tl.second is not None:
                    k = tl.second if chart.metric_index == i else i
                    value = rows[sec][k]
                    reading = (
                        "Нет данных"
                        if value is None
                        else f"{tick_text(value)} {METRICS[k][1]}"
                    )
                    extra = f"\n  {METRICS[k][0]} · {reading}  "
                note = (
                    "\n  " + codes + "  "
                    if sec == 300 and hasattr(root, "code_line")
                    else ""
                )
                chart.show_hover(sec, extra + note)
            else:
                chart.hide_hover()

    def select_interval(a, b):
        if min(a, b) > tl.limit:
            return
        tl.anchor = None
        tl.selection = min(a, b), min(tl.limit, max(a, b))
        update_stats()

    def choose_range():
        if tl.selection:
            tl.selection = None
        elif tl.anchor is None:
            tl.anchor = tl.position
        else:
            select_interval(tl.anchor, tl.position)
            return
        update_stats()

    def update_stats():
        for chart in charts:
            chart.show_region(tl.selection)
        interval.setText(
            "Снять выделение"
            if tl.selection
            else "Конец участка"
            if tl.anchor is not None
            else "Начало участка"
        )
        interval.setAccessibleName(interval.text())
        left, right = tl.selection or (root.chart.begin, min(tl.limit, root.chart.end))
        prefix = (
            "Участок" if tl.selection else "На экране"
        ) + f" · {clock(left)}–{clock(right)}"
        if tl.anchor is not None:
            prefix = f"Начало в {clock(tl.anchor)}. Выберите конец. " + prefix
        summaries = [prefix]
        for k in (i, tl.second):
            if k is None:
                continue
            *nums, gap = series.stats([r[k] for r in rows[left : right + 1]])
            values = ["—" if v is None else number(round(v, 2)) for v in nums]
            title, unit, _ = METRICS[k]
            side = "Справа · " if combined and k != i else ""
            summaries.append(
                f"{side}{title}, {unit} · Мин. {values[0]} · Сред. {values[1]} · Макс. {values[2]} · Пропусков {gap}"
            )
        stat.setText("\n".join(summaries))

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
        if hasattr(root, "code_line"):
            root.code_line.setVisible(tl.limit >= 300)
            root.code_info.setVisible(tl.limit >= 300)
        for c in charts:
            k = c.metric_index
            if tl.live and pos > root.drawn:
                for t in range(root.drawn + 1, pos + 1):
                    c.samples[t] = rows[t][k]
                    if t % 10 == 0:
                        c.values[t // 10] = c.samples[t]
                if c.empty is not None and any(v is not None for v in c.samples):
                    c.empty.hide()
                c.draw_series(c.smooth)
            window = c.samples[left : min(tl.limit, left + tl.span) + 1]
            *nums, _ = series.stats(window)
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
        if combined:
            k = tl.second
            for t in range(root.drawn + 1, pos + 1):
                root.overlay.samples[t] = rows[t][k]
            right = min(tl.limit, left + tl.span)
            root.overlay.update(left, right, pos, win.timeline_zero)
            second_value = rows[pos][k]
            current.setText(
                current.text()
                + "  ·  "
                + (
                    "—"
                    if second_value is None
                    else number(second_value) + " " + METRICS[k][1]
                )
            )
        root.drawn = tl.limit
        update_stats()
        root.caption.setText(
            clock(pos) + " / 10:00" + (" · Нет данных" if rows[pos][i] is None else "")
        )
        play.setText("Пауза" if timer.isActive() else "Пуск")
        play.setAccessibleName(play.text())
        play.symbol = "pause" if timer.isActive() else "play"
        play.update()
        record.setText("Завершить запись" if tl.start is not None else "Начать запись")
        record.setAccessibleName(record.text())
        record.symbol = "stop" if tl.start is not None else "clip"
        record.update()
        play.setDisabled(tl.live and pos >= 600)

    def zoom(m):
        tl.span = m * 60
        reload()

    def seek(t):
        nonlocal last_ms
        try:
            tl.seek(t)
            last_ms = elapsed.elapsed()
            if tl.position == 600:
                run(False)
                return
        except UsbError as exc:
            win.notify(str(exc))
        update()

    def account():
        nonlocal last_ms
        if timer.isActive():
            now = elapsed.elapsed()
            if not win.sheet and tl.running:
                tl.advance(now - last_ms)
            last_ms = now

    def run(active):
        nonlocal last_ms
        tl.running = active and tl.position < 600
        if tl.running:
            last_ms = elapsed.elapsed()
            timer.start(1000 // tl.speed)
        else:
            timer.stop()
        update()

    def tick():
        account()
        if tl.position == 600:
            timer.stop()
            reload()
        else:
            update()

    def change_speed(k):
        account()
        tl.speed = k
        run(tl.running)

    def toggle():
        if timer.isActive():
            account()
            run(False)
        else:
            if tl.position >= 600:
                if tl.live:
                    return
                tl.seek(0)
            run(True)

    def recording():
        was_recording = tl.start is not None
        account()
        if was_recording and tl.start is None:
            timer.stop()
            reload()
            return
        if tl.start is None:
            if tl.position >= 600:
                win.notify("Выберите начало отрезка до конца записи.")
                return
            tl.start = tl.position
            run(True)
        else:
            tl.finish()
            timer.stop()
            reload()

    def take(snapshot):
        account()
        run(False)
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
        account()
        run(False)
        dlg = Dialog(win, c.kind)

        def jump():
            tl.finish()
            tl.live = False
            tl.limit = 600
            tl.position = c.at
            tl.selection = tl.anchor = None
            reload()
            win.active.chart_view.verticalScrollBar().setValue(0)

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
    root.account_time = account
    root.drawn = tl.limit
    run(tl.running)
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
