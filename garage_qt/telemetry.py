"""Просмотр проверенных измерений. Общая ось времени без интерполяции."""

from PySide6 import QtWidgets as W
import pyqtgraph as pg

from garage import readiness, series
from garage.usb import UsbError
from .design import column, row
from .dialogs import Dialog, paragraph, select, separator
from .section import save_file
from .widgets import Button


def readiness_rows(body, theme, address, check, missing="Не проверен"):
    body.addSpacing(10)
    body.addWidget(separator())
    body.addWidget(paragraph("Ответ " + address + " · 0101", 15, "text", 34))
    if check is None:
        body.addWidget(paragraph("Лампа · неизвестно\nСамотесты · " + missing))
        return
    body.addWidget(paragraph(check.ignition + " · с момента сброса ошибок"))
    body.addWidget(paragraph(check.summary, 14, "text", 51))
    for name, status in check.tests:
        state = paragraph(status, 13, "sub", 26)
        if status in (readiness.PENDING, readiness.DONE):
            state.setStyleSheet(
                "font-size:13px;color:"
                + (theme.amber if status == readiness.PENDING else theme.mint)
            )
        body.addLayout(row((paragraph(name, 13, "text", 26), 3), (state, 2)))


def channels(doc):
    series.check_trace(doc)
    groups = {}
    for sample in doc["points"]:
        for address, value in sample["values"].items():
            groups.setdefault((address, sample["pid"]), []).append((sample["t"], value))
    return groups


def channel_name(key):
    address, pid = key
    return f"{address}  ·  {series.NAMES[series.PIDS.index(pid)]}"


def overview(body, theme, record, data):
    from garage.results import STATES

    try:
        doc = series.trace_document(
            record["protocol"], data["trace"], data.get("marks", [])
        )
        groups = channels(doc)
    except (TypeError, KeyError, ValueError, UsbError):
        body.addWidget(
            paragraph("Повреждённая запись. Показания не подтверждены.", 14, "hot")
        )
        return
    last = doc["points"][-1]["t"]
    state = {
        "ok": "Запись завершена",
        "partial": "Есть пропуски",
        "cancelled": "Остановлено вручную",
        "error": "Обмен прерван",
    }.get(record["status"], STATES.get(record["status"], "Запись прервана"))
    body.addWidget(
        paragraph(
            f"{state}   ·   Последний ответ {last:g} с   ·   Меток {len(doc['marks'])}",
            14,
            "text",
        )
    )
    if record["status"] in ("error", "cancelled"):
        body.addWidget(paragraph("Сохранена только полученная часть записи."))
    for key, points in groups.items():
        address, pid = key
        if pid == 1:
            value = points[0][1]
            readiness_rows(
                body,
                theme,
                address,
                readiness.decode(value) if value is not None else None,
            )
        else:
            body.addWidget(separator())
            body.addWidget(paragraph(channel_name(key), 14, "text"))
            body.addWidget(paragraph(series.describe(points, pid)))
    requested = data.get("requested")
    if isinstance(requested, list):
        absent = [
            series.NAMES[i]
            for i, pid in enumerate(series.PIDS)
            if pid in requested and not any(k[1] == pid for k in groups)
        ]
        if absent:
            body.addWidget(
                paragraph(
                    "Не вошли в запись · "
                    + ", ".join(absent)
                    + ". Проверьте карты в «Возможностях»."
                )
            )
    if any(pid == 66 for _, pid in groups):
        body.addWidget(
            paragraph(
                "Напряжение на блоке управления не показывает ёмкость аккумулятора."
            )
        )


def view(win, doc, caption):
    groups = channels(doc)
    dlg = Dialog(win, "Графики записи", wide=True)
    t = win.theme
    keys = list(groups)
    names = {i: channel_name(k) for i, k in enumerate(keys)}
    numeric = {i: n for i, n in names.items() if keys[i][1] not in series.STATES}
    first = next(iter(numeric), 0)
    second = next(
        (i for i in numeric if keys[i][0] == keys[first][0] and i != first),
        next((i for i in numeric if i != first), -1),
    )
    primary = select("channel", names, first, "Адрес и параметр")
    secondary = select(
        "secondChannel", {-1: "Один график", **numeric}, second, "Второй график"
    )
    ranges = select(
        "ranges",
        {
            -1: "Вся запись",
            **{
                i: f"Метка {i + 1} · {at:.2f} с ± 30 с"
                for i, at in enumerate(doc["marks"])
            },
            -2: "Участок А",
            -3: "Участок Б",
        },
        -1,
        "Диапазон просмотра и экспорта",
    )
    end = max([doc["points"][-1]["t"], *doc["marks"]])
    stack = column(paragraph(caption), ranges, gap=9)
    plots = []
    summaries = []
    status = paragraph("", 14, "text")
    channel_list = [primary, secondary]
    for i, control in enumerate(channel_list):
        plot = pg.PlotWidget(background=t.card)
        plot.setObjectName("tracePlot" + str(i))
        plot.setFixedHeight(max(158, min(220, int(win.height() * 0.215))))
        plot.setMenuEnabled(False)
        plot.hideButtons()
        plot.setMouseEnabled(x=False, y=False)
        plot.showGrid(x=True, y=True, alpha=0.16)
        for side in ("left", "bottom"):
            axis = plot.getAxis(side)
            axis.enableAutoSIPrefix(False)
            axis.setPen(t.stroke)
            axis.setTextPen(t.sub)
        plot.getAxis("left").setWidth(86)
        plot.setLabel("bottom", "Время от начала", units="с", color=t.sub)
        if i:
            plot.setXLink(plots[0])
        plots.append(plot)
        summary = paragraph("", 12)
        summaries.append(summary)
        stack.addWidget(control)
        stack.addWidget(plot)
        stack.addWidget(summary)
        if i == 0:
            stack.addWidget(status)

    stack.addWidget(separator())
    stack.addWidget(paragraph("Сравнение участков · секунды от начала", 15, "text"))
    bounds = []
    for i, title in enumerate(("А", "Б")):
        fields = []
        for j in range(2):
            box = W.QDoubleSpinBox()
            box.setAccessibleName(title + (" · начало" if j == 0 else " · конец"))
            box.setObjectName(f"interval{i}{j}")
            box.setStyleSheet(
                f"QDoubleSpinBox {{background:{t.field};border:1px solid {t.stroke};border-radius:8px;padding:0 10px;}} QDoubleSpinBox:focus {{border-color:{t.amber};}}"
            )
            box.setButtonSymbols(W.QAbstractSpinBox.NoButtons)
            box.setDecimals(6)
            box.setRange(0, end)
            box.setValue((0, end / 2, end / 2, end)[i * 2 + j])
            box.setKeyboardTracking(False)
            box.setMinimumHeight(38)
            box.setMinimumWidth(0)
            fields.append(box)
        bounds.append(fields)
        line = row(
            paragraph(title, 14, "text"), (fields[0], 1), paragraph("—"), (fields[1], 1)
        )
        if dlg.narrow:
            line.setDirection(W.QBoxLayout.TopToBottom)
        stack.addLayout(line)
    comparison = paragraph("", 13, "text", 64)
    stack.addWidget(comparison)
    stack.addWidget(
        paragraph(
            "Для сохранения участка выберите его в списке над графиками. В файл войдут все параметры за выбранное время."
        )
    )

    def limits():
        return [(left.value(), right.value()) for left, right in bounds]

    def current():
        index = ranges.currentData()
        if index == -1:
            return 0, end
        if index >= 0:
            at = doc["marks"][index]
            return max(0, at - 30), min(end, at + 30)
        return limits()[-index - 2]

    def show():
        left, right = current()
        valid = left <= right
        answers = []
        for n, control in enumerate(channel_list):
            idx = control.currentData()
            visible = idx != -1 and (n == 0 or idx != primary.currentData())
            plot = plots[n]
            summary = summaries[n]
            summary.setVisible(visible)
            plot.clear()
            plot.setVisible(visible and keys[idx][1] not in series.STATES)
            if not visible:
                continue
            key = keys[idx]
            pid = key[1]
            rows = groups[key]
            pts = [(x, v) for x, v in rows if left <= x <= right]
            summary.setText(
                series.describe(pts, pid) if valid else "Начало участка позже конца."
            )
            answers.append(channel_name(key))
            for letter, (a, b) in zip(("А", "Б"), limits()):
                selected = [p for p in rows if a <= p[0] <= b]
                answers.append(
                    letter
                    + " · "
                    + (
                        series.describe(selected, pid)
                        if a <= b
                        else "Начало позже конца."
                    )
                )
            if pid in series.STATES:
                states = []
                for x, v in pts:
                    value = series.state_text(pid, v)
                    if not states or states[-1][1] != value:
                        states.append((x, value))
                status.setText("\n".join(f"{x:g} с · {v}" for x, v in states))
                continue
            unit = series.UNITS[series.PIDS.index(pid)]
            plot.setLabel("left", unit, color=t.sub)
            color = t.amber if n == 0 else t.sky
            plot.plot(
                [x for x, v in pts],
                [float("nan") if v is None else v for x, v in pts],
                connect="finite",
                pen=pg.mkPen(color, width=2),
                antialias=True,
                symbol="o",
                symbolSize=5,
                symbolPen=None,
                symbolBrush=color,
            )
            for x in doc["marks"]:
                if left <= x <= right:
                    plot.addLine(x=x, pen=pg.mkPen(t.violet, width=1.5))
            plot.enableAutoRange(axis="y")
        status.setVisible(keys[primary.currentData()][1] in series.STATES)
        plots[0].setXRange(left, max(left + 0.01, right), padding=0.015)
        comparison.setText("\n".join(answers))

    def save(fmt):
        try:
            part = (
                doc if ranges.currentData() == -1 else series.segment(doc, *current())
            )
        except UsbError as exc:
            comparison.setText(str(exc))
            return
        save_file(win, "Показания." + fmt, lambda p: series.save_trace(p, part))

    stack.addLayout(
        row(
            *[
                Button("save:" + fmt, fmt.upper(), "save", lambda f=fmt: save(f))
                for fmt in ("csv", "json")
            ]
        )
    )
    for control in (*channel_list, ranges):
        control.currentIndexChanged.connect(show)
    for pair in bounds:
        for box in pair:
            box.valueChanged.connect(show)
    show()
    dlg.present(stack, 922)


def example():
    """Обособленный пример. Не создаёт историю и не подменяет данные проверки."""
    samples = []
    for i in range(24):
        for pid, t, value in (
            (12, i * 1.25, 900 + (i % 8) * 200),
            (11, i * 1.25 + 0.51, 37 + (i % 9) * 3),
        ):
            data = (value * 4 if pid == 12 else value).to_bytes(
                2 if pid == 12 else 1, "big"
            )
            raw = [f"7E8 {len(data) + 2:02X} 41 {pid:02X} " + data.hex(" ").upper()]
            if i in (5, 6, 16) and pid == 12:
                raw = ["NO DATA"]
            samples.append(
                dict(
                    t=t, pid=pid, raw=raw, values=series.decode(pid, "6", raw, {"7E8"})
                )
            )
    return dict(
        format="garage.trace.demo.v1",
        source="fixture",
        protocol="6",
        points=samples,
        marks=[17.5],
    )
