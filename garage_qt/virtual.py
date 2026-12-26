"""Виртуальная панель. Ни один обработчик не вызывает драйвер."""

import math
from pathlib import Path

from PySide6 import QtCore as C
from PySide6 import QtGui as G
from PySide6 import QtWidgets as W

from garage import PROFILES
from garage.usb import UsbError
from garage.virtual_config import LABELS, PanelState, diff, value

from .design import column
from .dialogs import Dialog, notice, paragraph, select
from .section import buttons, field, form, page, panel, save_file, split, tabs
from .widgets import Action, Button, Ink, box, text


class Switch(Action):
    def __init__(self, title, hint):
        self.hint = hint
        super().__init__("", title, lambda: None, 75)
        self.setCheckable(True)
        self.setToolTip(hint)

    def draw(self, p, t, w, h):
        text(p, 0, 24, self.text(), t.text, 14, True, limit=w - 55)
        text(p, 0, 49, self.hint, t.sub, 12, limit=w - 55)
        box(
            p,
            C.QRectF(w - 41, 25, 40, 22),
            11,
            t.amber if self.isChecked() else t.stroke,
        )
        p.setPen(C.Qt.NoPen)
        p.setBrush(G.QColor("#14191f" if self.isChecked() else "#ffffff"))
        p.drawEllipse(C.QPointF(w - 12 if self.isChecked() else w - 30, 36), 8, 8)
        p.setPen(G.QColor(t.rule))
        p.drawLine(0, h - 1, w, h - 1)


class Cluster(W.QWidget):
    def __init__(self, state, stamp, km):
        super().__init__()
        self.setObjectName("cluster")
        self.state = state
        self.km = km
        self.stamp = stamp
        self.setFixedHeight(148)

    def paintEvent(self, event):
        d = self.state.draft
        with G.QPainter(self) as p:
            p.setRenderHint(G.QPainter.Antialiasing)
            box(p, self.rect(), 16, "#101924")
            w = self.width()
            color = G.QColor("#ffbc50")
            color.setAlphaF(0.28 + 0.007 * d["light"])
            color = color.name(G.QColor.HexArgb)
            p.translate(0, -6)
            r = min(55, w * 0.162)
            for x, unit, values in (
                (r + 9, "× 1000", (0, 2, 4, 6, 8)),
                (w - r - 9, "км/ч", (0, 60, 120, 180, 240)),
            ):
                p.setBrush(C.Qt.NoBrush)
                p.setPen(G.QPen(G.QColor("#8391a1"), 1.4))
                p.drawEllipse(C.QPointF(x, 76), r, r)
                for i in range(41):
                    angle = math.radians(140 + i * 6.5)
                    a, b = math.cos(angle), math.sin(angle)
                    p.setPen(G.QPen(G.QColor(color if i % 10 == 0 else "#667381"), 1.4))
                    p.drawLine(
                        C.QPointF(x + (r - 6) * a, 76 + (r - 6) * b),
                        C.QPointF(x + (r - 10) * a, 76 + (r - 10) * b),
                    )
                    if i % 10 == 0 and r >= 46:
                        text(
                            p,
                            x + (r - 19) * a,
                            76 + (r - 19) * b,
                            str(values[i // 10]),
                            "#c2cfdf",
                            9,
                            align="center",
                        )
                p.setPen(G.QPen(G.QColor(color), 2))
                p.drawLine(C.QPointF(x, 76), C.QPointF(x - r * 0.61, 76 + r * 0.22))
                p.setBrush(G.QColor(color))
                p.drawEllipse(C.QPointF(x, 76), 3, 3)
                text(p, x, 99, unit, color, 10, align="center")
            center = w - 4 * r - 23
            box(p, C.QRectF(w / 2 - center / 2, 36, center, 79), 8, "#1d2834")
            for y, line in [
                (19, "←  3 вспышки  →" if d["comfort"] else "←       →"),
                (50, self.stamp if d["clock"] else ""),
                (75, self.km),
                (99, "Поездка 16,4 км" if d["trip"] else ""),
                (128, "Воздух +18 °C" if d["temp"] else ""),
            ]:
                text(
                    p,
                    w / 2,
                    y,
                    line,
                    color,
                    13 if y == 75 else 11,
                    y == 75,
                    align="center",
                    limit=center,
                )
            text(
                p,
                w / 2,
                144,
                ("Свет после выхода" if d["follow"] else "Задержка света")
                + " · "
                + str(d["delay"])
                + " с",
                color,
                12,
                align="center",
            )


def configuration(win):
    key = win.config_profile or (win.demo.profile if win.demo else None)
    root = page(
        win,
        "Возможности" if win.metrics.inner < 423 else "Возможности · Симулятор",
        "Симулятор · Изменение реальных настроек исключено",
    )
    from .adapter_card import shortcut
    from .catalog import launch

    root.body.addWidget(shortcut(win))
    root.body.addWidget(launch(win))
    if key not in PROFILES:
        root.body.addWidget(
            paragraph("Для этой машины нет учебной панели. Выберите отдельный пример.")
        )

        def choose(profile):
            win.config_profile = profile
            win.config_tab = "functions"
            win.redraw()

        for profile, title in PROFILES.items():
            root.body.addWidget(
                Button("panel:" + profile, title, "flask", lambda p=profile: choose(p))
            )
        root.body.addStretch()
        return root
    try:
        if key not in win.training_config:
            win.training_config[key] = PanelState(win.config_path, key)
        state = win.training_config[key]
    except (ValueError, UsbError):
        root.body.addWidget(
            paragraph(
                "Не удалось проверить историю настроек. Файл сохранён без изменений."
            )
        )
        return root

    def tab(name):
        win.config_tab = name
        win.redraw(preserve=True)

    choice = select("profile", PROFILES, key, "Учебная машина")

    def switch():
        win.config_profile = choice.currentData()
        tab("functions")

    choice.currentIndexChanged.connect(switch)
    root.body.addWidget(
        notice(
            win.theme,
            "Настройки меняют только учебную модель. Доступность функций в автомобиле не подтверждена.",
            "amber",
            "shield",
            51,
        )
    )
    group = tabs(
        win,
        *[
            Button(
                "config:" + n,
                title,
                "",
                lambda n=n: tab(n),
                mode="plain" if win.config_tab == n else "ghost",
                height=37,
                width=w,
            )
            for n, title, w in (
                ("functions", "Функции", 91),
                ("copies", "Копии", 66),
                ("journal", "Журнал", 80),
            )
        ],
    )
    choice.setFixedWidth(min(win.metrics.inner, 228))
    root.body.addLayout(buttons(win, group, None, choice))

    def preview(values, title="Изменения"):
        changes = diff(state.current, values)
        if not changes:
            win.notify("Эти значения уже применены.")
            return
        dlg = Dialog(win, "Применить в симуляторе?")
        stack = column(
            paragraph(PROFILES[key] + " · Только виртуальная панель", height=32),
            *[paragraph(x, 14, "text", 32) for x in changes],
        )

        def apply():
            try:
                state.save(title, target=values)
            except UsbError as exc:
                win.notify(str(exc))
                return
            tab("functions")

        dlg.footer(stack, "apply", "Применить", "check", apply, 180)
        dlg.present(stack, min(640, 356 + 42 * len(changes)))

    def backup():
        name, body = field("copy", "Название копии")

        def save():
            state.save(name.text(), copy=True)
            return lambda: tab("copies")

        form(win, "Копия применённой версии", body, save, 300)

    def load():
        path = W.QFileDialog.getOpenFileName(win, "Учебная копия", "", "JSON (*.json)")[
            0
        ]
        if path:
            try:
                preview(state.load(Path(path)), "Импорт копии")
            except (ValueError, OSError, UsbError):
                win.notify(
                    "Копия другой машины, неверная версия или повреждённый файл."
                )

    def refresh():
        del win.training_config[key]
        tab("functions")

    if win.config_tab == "functions":
        count = paragraph("", tone="text", height=26)
        count.setObjectName("pendingCount")
        root.body.addWidget(count)
        left, right = split(win, root)
        controls = panel(win, left, "Скрытые функции", True)
        controls.setSpacing(4)
        display = panel(win, right, "Предпросмотр")
        display.setSpacing(0)
        car = win.lab.cards.get("demo-" + key) if win.in_demo else None
        km = (
            f"{car.km:,} км".replace(",", " ") if car and car.km is not None else "Демо"
        )
        cluster = Cluster(
            state,
            win.demo.stamp[-5:] if win.demo and key == win.demo.profile else "12:00",
            km,
        )
        changes = paragraph("", height=26)
        changes.setTextFormat(C.Qt.RichText)

        def update():
            lines = diff(state.current, state.draft)
            count.setText(
                f"Изменено параметров · {len(lines)}"
                if lines
                else "Правок нет · применена текущая версия"
            )
            if lines:
                parts = []
                for name, change in (line.split(" · ", 1) for line in lines):
                    before, after = change.split(" → ")
                    parts.append(
                        f'<p style="margin-top:12px;margin-bottom:12px"><b>{name}</b></p><p style="margin-bottom:26px">{before} → <b style="color:{win.theme.amber}">{after}</b></p>'
                    )
                changes.setMinimumHeight(81 * len(parts) - 13)
                changes.setText("".join(parts))
            else:
                changes.setMinimumHeight(36)
                changes.setText(
                    "Изменений нет. Измените параметр, чтобы сравнить с применённой версией."
                )
            preview_button.setEnabled(bool(lines))
            cluster.update()

        hints = {
            "trip": "Дополнительная строка с данными поездки",
            "temp": "Наружная температура на дисплее",
            "clock": "Время сеанса на приборной панели",
            "comfort": "Три вспышки при коротком нажатии",
            "follow": "Освещение пути после выхода из машины",
        }
        lighting = panel(win, left, "Освещение")
        for k in (*hints, "light", "delay"):
            title = LABELS[k]
            if k in ("light", "delay"):
                ctrl = W.QSlider(C.Qt.Horizontal)
                ctrl.setRange(*((10, 100) if k == "light" else (0, 90)))
                ctrl.setSingleStep(5)
                ctrl.setPageStep(10)
                ctrl.setValue(state.draft[k])
                title += ", %" if k == "light" else ", с"
                out = paragraph(value(k, state.draft[k]), height=25)
                out.setFixedWidth(61)

                def slide(n, k=k, out=out, ctrl=ctrl):
                    # Перетаскивание и щелчок по шкале не учитывают singleStep.
                    rounded = round(n / 5) * 5
                    if n != rounded:
                        ctrl.setValue(rounded)
                        return
                    state.draft[k] = n
                    out.setText(value(k, n))
                    update()

                ctrl.valueChanged.connect(slide)
                lighting.addLayout(
                    buttons(win, Ink(title, 13, 31, "text"), ctrl, out, limit=475)
                )
            else:
                ctrl = Switch(title, hints[k])
                ctrl.setChecked(state.draft[k])

                def change(enabled, k=k):
                    state.draft[k] = enabled
                    update()

                ctrl.toggled.connect(change)
                controls.addWidget(ctrl)
            ctrl.setAccessibleName(title)
            ctrl.setObjectName("setting:" + k)
        display.addWidget(cluster)
        display.addWidget(
            paragraph("Изменения появятся в журнале после подтверждения.")
        )
        summary = panel(win, right, "Изменения")
        summary.addWidget(changes)
        preview_button = Button(
            "preview",
            "Проверить изменения",
            "eye",
            lambda: preview(state.draft.copy()),
            mode="prime",
        )
        update()

        def discard():
            state.draft = state.current.copy()
            tab("functions")

        if win.metrics.inner < 935:
            root.body.insertWidget(root.body.indexOf(count) + 1, preview_button)
        else:
            summary.addWidget(preview_button)
        summary.addWidget(Button("discard", "Отменить правки", "reset", discard))
        saved = panel(win, right, "Применённая версия")
        saved.addWidget(
            paragraph(
                "Исходные значения"
                if not state.revisions
                else state.revisions[-1][2]
                + " · "
                + state.revisions[-1][1][:16].replace("T", " ")
            )
        )
        for k, title in LABELS.items():
            saved.addWidget(
                paragraph(title + " · " + value(k, state.current[k]), height=21)
            )
    else:
        copies = win.config_tab == "copies"
        controls = panel(
            win, root, "Именованные копии" if copies else "Журнал изменений", True
        )
        entries = state.copies if copies else state.revisions
        if not entries:
            controls.addWidget(
                paragraph(
                    "Здесь пока нет записей. Сохраните именованную копию применённой версии."
                    if copies
                    else "Журнал заполнится после подтверждения первого изменения.",
                    height=76,
                )
            )
        if copies:
            controls.addWidget(
                notice(
                    win.theme,
                    "Копия не меняет применённую версию. При восстановлении сначала проверьте список отличий.",
                    "sky",
                    "info",
                    78,
                )
            )
        for n, stamp, name, values in reversed(entries):
            controls.addLayout(
                buttons(
                    win,
                    paragraph(name + " · " + stamp[:16].replace("T", " "), height=56),
                    Button(
                        ("restore:" if copies else "rev:") + str(n),
                        "Восстановить",
                        "reset",
                        lambda v=values: preview(v, "Возврат к версии"),
                    ),
                )
            )
    previous = state.revisions[-2][-1] if len(state.revisions) > 1 else state.original
    root.body.addLayout(
        buttons(
            win,
            Button("makecopy", "Создать копию", "add", backup),
            Button(
                "backup",
                "Экспорт JSON",
                "save",
                lambda: save_file(win, "config.json", state.export),
            ),
            Button("importConfig", "Открыть копию", "upload", load),
        )
    )
    root.body.addLayout(
        buttons(
            win,
            Button(
                "undo",
                "Предыдущие",
                "back",
                lambda: preview(previous, "Предыдущая версия"),
            ),
            Button(
                "factory",
                "Исходные",
                "reset",
                lambda: preview(state.original, "Исходные значения"),
            ),
            Button(
                "refresh",
                "Обновить",
                "list",
                lambda: win.show_sheet(
                    "Обновить версию?",
                    "Несохранённые правки будут отменены.",
                    ("reload", "Обновить", refresh),
                ),
            ),
        )
    )
    root.body.addStretch()
    return root
