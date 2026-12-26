"""Диагностика, воспроизведение и измерительные графики."""

from datetime import datetime
from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W
from garage.display import SCENES, NAMES, FAILURES
from garage.elm_display import render_session
from garage.library import ROOT
from garage.report import response, result, _measurement
from garage.virtual_elm import simulate
from garage.workshop import (
    clock,
    number,
    series,
    summary,
    instruments,
    export_trip,
    export_csv,
)
from .study import Study
from .design import (
    CheckBox,
    arrange,
    btn,
    card,
    column,
    combo,
    details,
    entries,
    icon,
    label,
    row,
    responsive,
    table,
)
from .plots import Chart, LABELS, UNITS_LIST
from .preflight import check_pc


class Timeline(W.QSlider):
    def mousePressEvent(self, event):
        if event.button() == C.Qt.LeftButton:
            self.setValue(
                round(
                    self.maximum()
                    * max(0, min(1, (event.position().x() - 8) / (self.width() - 16)))
                )
            )
        super().mousePressEvent(event)


class Drive(W.QWidget):
    def __init__(self, window):
        super().__init__()
        self.win = w = window
        self.large = w.page == "monitor"
        self.record = w.trip.record
        self.arrays = [series(self.record, i) for i in range(3)]
        self.settings = w.car.config().settings
        self.timer = C.QTimer(self)
        self.timer.setInterval(330)
        self.timer.timeout.connect(self.tick)
        self.plots = []
        self.values = []
        self.layout_main = column(gap=12)
        self.setLayout(self.layout_main)
        trips = w.car.trips()
        self.select = combo(
            [
                SCENES[t["scenario"]]
                if t["origin"] == "example"
                else f"Импорт № {t['id']} · {t['filename']}"
                for t in trips
            ],
            next(i for i, t in enumerate(trips) if t["id"] == w.trip.id),
        )
        self.select.setAccessibleName("Учебная поездка")
        self.select.activated.connect(lambda i: w.choose(trips[i]["id"]))
        self.shots = btn("Снимки", self.history)
        self.shot_count()
        toolbar = responsive(
            w,
            row(label("Поездка", "muted"), (self.select, 1)),
            responsive(
                w,
                row(
                    btn("Импорт", self.import_trip),
                    btn("JSON", lambda: self.export("json")),
                    btn("CSV", lambda: self.export("csv")),
                ),
                row(self.shots, btn("Снимок", self.snapshot)),
                limit=460,
            ),
            limit=630,
        )
        self.layout_main.addLayout(toolbar)
        if self.large:
            self.monitor()
        else:
            self.mini()
        self.controls()
        if not self.large:
            self.diagnostic()
        self.seek(w.seconds)

    def import_trip(self):
        self.pause()
        path = W.QFileDialog.getOpenFileName(
            self, "Учебная поездка", str(ROOT / "examples"), "JSON (*.json)"
        )[0]
        if path:
            trip = self.win.car.import_trip(Path(path))
            self.win.choose(trip.id)

    def export(self, kind):
        self.pause()
        name = f"Garage Lab-SIM-{self.record.profile}-{self.record.scenario}-{self.win.seconds}s.{kind}"
        path = W.QFileDialog.getSaveFileName(
            self,
            "Сохранить новую копию",
            name,
            f"{kind.upper()} (*.{kind})",
            options=W.QFileDialog.DontConfirmOverwrite,
        )[0]
        if path:
            if kind == "json":
                export_trip(
                    Path(path), self.record, self.win.seconds, self.win.trip.freeze
                )
            else:
                export_csv(Path(path), self.record)
            self.win.notify("Копия сохранена.")

    def shot_count(self):
        self.shots.setText(f"Снимки ({len(self.win.car.snapshots())})")
        self.shots.setEnabled(bool(self.win.car.snapshots()))

    def snapshot(self):
        self.pause()
        self.win.save(snapshot=True)
        self.shot_count()
        self.win.notify("Снимок добавлен в список этой машины.")

    def history(self):
        self.pause()
        menu = W.QMenu(self)
        for shot in self.win.car.snapshots():
            when = datetime.fromisoformat(shot["created"]).strftime("%d.%m %H:%M")
            text = f"{clock(shot['seconds'])}    {SCENES[shot['scenario']]}   ·   {LABELS[shot['metric']]}    {when}"
            menu.addAction(text).triggered.connect(
                lambda _, s=shot: self.win.choose(s["trip"], s["seconds"], s["metric"])
            )
        menu.exec(self.shots.mapToGlobal(C.QPoint(0, self.shots.height())))
        menu.deleteLater()

    def choose_metric(self, index):
        self.win.metric_index = index
        self.win.library("monitor")

    def chart_for(self, i, small=False):
        gaps = {
            frame.seconds: FAILURES[frame.readings[i].status]
            for frame in self.record.frames
            if frame.readings[i].status != "ok"
        }
        return Chart(
            self.win.theme,
            self.arrays[i],
            i,
            small=small,
            smooth=self.win.smooth,
            gaps=gaps,
        )

    def mini(self):
        items = responsive(self.win, gap=11)
        for i, name in enumerate(LABELS[:3]):
            tint = self.win.theme.colors[i]
            value = label("", "metric")
            value.setStyleSheet(f"color:{tint};")
            self.values.append(value)
            header = btn(name, lambda n=i: self.choose_metric(n))
            header.setIcon(icon(("rpm", "temp", "speed")[i], tint))
            header.setStyleSheet(
                "text-align:left;background:transparent;padding:0;border:none;font-size:14px;"
            )
            chart = self.chart_for(i, small=True)
            chart.seek.connect(lambda sec, n=i: self.open_chart(n, sec))
            self.plots.append(chart)
            block = card(
                header,
                row(value, label(UNITS_LIST[i], "muted"), None),
                (chart, 1),
                pad=12,
                gap=5,
            )
            block.setToolTip("Нажмите на график, чтобы открыть подробный мониторинг")
            items.addWidget(block, 1)
        self.layout_main.addLayout(items, 1)

    def open_chart(self, index, seconds):
        self.pause()
        self.win.seconds = seconds
        self.choose_metric(index)

    def monitor(self):
        w = self.win
        i = w.metric_index
        buttons = responsive(w, limit=580)
        for k, name in enumerate(LABELS[:3]):
            b = btn(name, lambda n=k: self.choose_metric(n))
            b.setCheckable(True)
            b.setChecked(k == i)
            buttons.addWidget(b)
        self.smoothing = CheckBox("Плавная линия")
        self.smoothing.setChecked(w.smooth)
        self.smoothing.toggled.connect(self.smooth)
        arrange(buttons, None, self.smoothing)
        self.layout_main.addLayout(buttons)
        self.current = label("", "metric")
        self.current.setStyleSheet(f"color:{w.theme.colors[i]};")
        self.chart = self.chart_for(i)
        self.chart.seek.connect(self.move)
        self.plots.append(self.chart)
        self.where = label("", "badge")
        self.extent = label("", "muted")
        self.chart.zoomed.connect(self.zoom_info)
        self.zoom_info(600)
        head = responsive(
            w,
            row(self.current, self.where),
            None,
            self.extent,
            row(
                btn("−", lambda: self.chart.zoom(1.5)),
                btn("+", lambda: self.chart.zoom(0.67)),
                btn("Вся запись", lambda: self.chart.set_span(0, 600)),
            ),
            limit=595,
        )
        self.extras = label("", "muted", True)
        note = label(
            "Шаг 10 с   ·   Щелчок выбирает точку, колесо меняет масштаб. Сводка за всю запись.",
            "muted",
            True,
        )
        stats = summary(self.arrays[i])
        status = responsive(w, gap=12, limit=595)
        for title, v in (
            ("Минимум", stats.minimum),
            ("Среднее", stats.average),
            ("Максимум", stats.maximum),
            ("Получено", f"{stats.count} из 61"),
            ("Пропуски", str(stats.missing)),
        ):
            fmt = number if title == "Среднее" else _measurement
            val = (
                v
                if isinstance(v, str)
                else (fmt(v) + " " + UNITS_LIST[i] if v is not None else "—")
            )
            status.addLayout(
                column(label(title, "muted"), label(val, "heading"), gap=2), 1
            )
        self.layout_main.addWidget(
            card(head, (self.chart, 1), note, status, self.extras, pad=16, gap=11), 1
        )

    def zoom_info(self, span):
        self.extent.setText("Масштаб  ×" + number(600 / span))

    def smooth(self, enabled):
        self.win.smooth = enabled
        self.win.settings.setValue("smooth", enabled)
        self.chart.draw_series(enabled)

    def controls(self):
        self.play = btn("Пуск", self.toggle, True)
        self.play.setMinimumWidth(94)
        self.slider = Timeline(C.Qt.Horizontal)
        self.slider.setRange(0, 60)
        self.slider.setAccessibleName("Время с начала записи, шаг 10 секунд")
        self.slider.valueChanged.connect(lambda n: self.move(n * 10))
        self.time = label("", "heading")
        self.layout_main.addWidget(
            card(
                responsive(
                    self.win,
                    self.play,
                    row(
                        label("00:00", "muted"),
                        (self.slider, 1),
                        label("10:00", "muted"),
                    ),
                    self.time,
                    gap=10,
                    limit=405,
                ),
                pad=11,
            )
        )
        self.pause()

    def diagnostic(self):
        self.summary = label("", "badge", True)
        self.by_address = btn(
            "По блокам", lambda: self.win.diagnose(Study.trip(self.win)), True
        )
        self.by_address.setObjectName("byAddress")
        bar = responsive(
            self.win,
            label("Двигатель", "heading"),
            label(self.record.ecu, "muted"),
            None,
            self.by_address,
            btn("Проверка ПК", lambda: check_pc(self)),
            btn("Виртуальный ELM327", self.virtual),
        )
        self.readings = table(
            ("Запрос", "Показатель", "Результат", "Ответ блока"), height=236
        )
        self.readings.horizontalHeader().setSectionResizeMode(0, W.QHeaderView.Fixed)
        self.readings.setColumnWidth(0, 90)
        self.layout_main.addWidget(
            card(bar, self.summary, (self.readings, 1), pad=14), 1
        )

    def virtual(self):
        self.pause()
        details(
            self,
            "Виртуальный ELM327",
            render_session(simulate(self.record, self.win.seconds), trace=True),
        )

    def pause(self):
        self.timer.stop()
        self.play.setIcon(icon("play", self.win.theme.contrast))
        self.play.setText("Пуск")

    def toggle(self):
        if self.timer.isActive():
            self.pause()
        else:
            if self.win.seconds == 600:
                self.seek(0)
            self.timer.start()
            self.play.setIcon(icon("pause", self.win.theme.contrast))
            self.play.setText("Пауза")

    def tick(self):
        self.seek(min(600, self.win.seconds + 10))
        if self.win.seconds == 600:
            self.pause()

    def move(self, sec):
        self.pause()
        self.seek(sec)

    def seek(self, sec):
        self.win.seconds = sec
        with C.QSignalBlocker(self.slider):
            self.slider.setValue(sec // 10)
        self.time.setText(clock(sec))
        readings = self.record.at(sec).readings
        for chart in self.plots:
            chart.select(sec)
        if self.large:
            r = readings[self.win.metric_index]
            self.current.setText(result(r))
            self.where.setText(clock(sec))
            extra = instruments(self.record, sec, self.settings)
            self.extras.setText("   ·   ".join(extra))
            self.extras.setVisible(bool(extra))
        else:
            for k, value in enumerate(self.values):
                v = readings[k].value
                value.setText("—" if v is None else _measurement(v))
            entries(
                self.readings,
                [(r.q, NAMES[r.q], result(r), response(r)) for r in readings],
            )
            codes = [c for r in readings[3:] for c in r.value or ()]
            gaps = [FAILURES[r.status] for r in readings if r.status != "ok"]
            msg = []
            if codes:
                msg.append(", ".join(codes))
                from garage.codes import catalog

                book = catalog()
                msg.extend(book.resolve(key).title for key in dict.fromkeys(codes))
                if book.warning:
                    msg.append(book.warning)
            if gaps:
                msg.extend(dict.fromkeys(gaps))
            if not msg:
                msg.append("Получено шесть ответов. Кодов двигателя нет.")
            frame = self.win.trip.freeze
            if frame and frame["code"] in (readings[3].value or ()):
                msg.append(
                    f"Стоп-кадр · {number(frame['rpm'])} об/мин, {frame['coolant_c']} °C, {frame['speed_kmh']} км/ч"
                )
            self.summary.setText("   ·   ".join(msg))
            self.summary.setStyleSheet(
                f"color:{self.win.theme.warning if gaps or codes else self.win.theme.accent};"
            )
