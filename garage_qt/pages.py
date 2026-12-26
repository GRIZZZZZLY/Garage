"""Учебный журнал работ, копии настроек, блоки и отчёты."""

from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W
from garage import PROFILES
from garage.config import PARAMETERS, Settings, compare
from garage.config_source import load_config
from garage.display import NAMES, SCENES
from garage.library import ROOT
from garage.report import (
    AUDIENCES,
    observe,
    compare_sessions,
    conclusion,
    discussion,
    change_text,
    delta,
    response,
    result,
)
from garage.report_html import save_report
from garage.source import TIMES
from garage.workshop import (
    WORK_TYPES,
    Work,
    initial,
    modules,
    instruments,
    save_json,
    setting,
    number,
    clock,
)
from .design import (
    btn,
    card,
    column,
    combo,
    confirm,
    details,
    entries,
    label,
    responsive,
    table,
    text_area,
)


class Service(W.QWidget):
    def __init__(self, w):
        super().__init__()
        self.win = w
        self.kind = combo(WORK_TYPES)
        self.day = W.QDateEdit(C.QDate.currentDate())
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("dd.MM.yyyy")
        self.km = W.QLineEdit()
        self.interval = W.QLineEdit()
        form = responsive(
            w,
        )
        for name, control, size in (
            ("Вид работы", self.kind, 3),
            ("Дата", self.day, 2),
            ("Пробег, км", self.km, 2),
            ("Интервал, км", self.interval, 2),
        ):
            control.setAccessibleName(name)
            form.addLayout(column(label(name, "muted"), control), size)
        form.addLayout(column(None, btn("Добавить", self.submit, True)))
        reminders = w.car.reminders()
        reminder = "     ·     ".join(
            f"{name}   {number(km)} км" for name, km in reminders.items()
        )
        self.jobs = w.car.works()
        self.rows = table(
            ("Дата", "Работа", "Пробег, км", "Интервал, км", "Далее, км"),
            [
                (a.day, a.kind, number(a.km), number(a.interval), number(a.next_km))
                for _, a in self.jobs
            ],
        )
        self.rows.horizontalHeader().setSectionResizeMode(
            1, W.QHeaderView.ResizeToContents
        )
        self.setLayout(
            column(
                card(
                    label("Новая работа", "heading"),
                    label(
                        "Учебный интервал задаёте вы. Регламент автомобиля не загружен.",
                        "muted",
                        True,
                    ),
                    form,
                ),
                card(
                    label("Следующие отметки", "heading"),
                    label(
                        reminder or "Добавьте работу, чтобы увидеть напоминание.",
                        "",
                        True,
                    ),
                ),
                (
                    card(
                        responsive(
                            w,
                            label("Журнал работ", "heading"),
                            None,
                            btn("Удалить выбранную", self.remove),
                        ),
                        (self.rows, 1),
                    ),
                    1,
                ),
                gap=14,
            )
        )

    def submit(self):
        values = [x.text().replace(" ", "") for x in (self.km, self.interval)]
        if not all(v.isdecimal() and len(v) <= 7 for v in values):
            raise ValueError("Введите пробег и интервал целыми числами.")
        job = Work(
            self.kind.currentText(),
            self.day.date().toString("yyyy-MM-dd"),
            *map(int, values),
        )
        self.win.car.add_work(job)
        self.win.redraw()
        self.win.notify(
            f"Работа добавлена. Следующая отметка — {number(job.next_km)} км."
        )

    def remove(self):
        i = self.rows.currentRow()
        if i < 0:
            raise ValueError("Выберите запись в журнале.")
        key, job = self.jobs[i]
        if confirm(
            self,
            "Удалить учебную запись?",
            f"{PROFILES[self.win.car.profile]} · {job.day} · {job.kind}",
        ):
            self.win.car.remove_work(key)
            self.win.redraw()


def changes_text(diff):
    return "\n".join(
        f"{c.parameter.label}    {setting(c.before, c.parameter.unit)}  →  {setting(c.after, c.parameter.unit)}"
        for c in diff.changes
    )


def stamp(iso):
    return datetime.fromisoformat(iso).strftime("%d.%m.%Y %H:%M:%S")


class Configuration(W.QWidget):
    def __init__(self, w):
        super().__init__()
        self.win = w
        self.car = w.car
        self.current = self.car.config()
        settings = w.drafts.get(self.car.profile, self.current.settings)
        self.controls = {}
        form = W.QFormLayout()
        form.setSpacing(10)
        form.setRowWrapPolicy(W.QFormLayout.WrapLongRows)
        for p in PARAMETERS:
            value = getattr(settings, p.key)
            control = combo(
                p.choices or ("Выкл", "Вкл"),
                p.choices.index(value) if p.choices else int(value),
            )
            control.setAccessibleName(p.label)
            control.currentIndexChanged.connect(self.preview)
            self.controls[p.key] = control
            form.addRow(
                label(p.label + (", " + p.unit if p.unit else ""), "", True), control
            )
        self.diff = label("", "", True)
        self.extras = label("", "muted", True)
        self.preview()
        preview = column(
            label("Предпросмотр", "heading"), self.diff, self.extras, None, gap=12
        )
        top = responsive(w, form, preview, gap=35)
        top.setStretch(1, 1)
        actions = responsive(
            w,
            btn(
                "Применить",
                lambda: self.apply(self.target, "Изменения применены"),
                True,
            ),
            btn("Отменить", self.cancel),
            None,
            btn(
                "Исходные настройки",
                lambda: self.apply(
                    initial(self.car.profile), "Восстановлены исходные настройки"
                ),
            ),
            btn(
                "Вернуть предыдущую",
                lambda: self.apply(
                    self.car.config(previous=True), "Возвращена предыдущая версия"
                ),
            ),
        )
        self.saved = self.car.backups()
        self.copies = combo(
            [f"№ {s['id']}  ·  {stamp(s['created'])}" for s in self.saved],
            placeholder="Пока нет копий",
        )
        self.copies.setAccessibleName("Копия настроек")
        restore = btn("Восстановить", self.restore)
        restore.setEnabled(bool(self.saved))
        self.setLayout(
            column(
                card(label("Настройки симулятора", "heading"), top, actions, gap=16),
                card(
                    label("Копии настроек", "heading"),
                    label(
                        "Сохраняются только применённые настройки текущего учебного профиля.",
                        "muted",
                        True,
                    ),
                    responsive(
                        w,
                        (self.copies, 1),
                        restore,
                        btn("Сохранить копию", self.backup, True),
                    ),
                    responsive(
                        w,
                        btn("Загрузить JSON", self.load),
                        btn("Сохранить JSON", self.export),
                        None,
                        btn("Журнал изменений", self.history),
                    ),
                ),
                None,
                gap=14,
            )
        )

    def preview(self):
        fields = {
            p.key: (
                int(self.controls[p.key].currentText())
                if p.choices
                else bool(self.controls[p.key].currentIndex())
            )
            for p in PARAMETERS
        }
        self.target = replace(self.current, settings=Settings(**fields))
        diff = compare(self.current, self.target)
        if diff.changes:
            self.win.drafts[self.car.profile] = self.target.settings
        else:
            self.win.drafts.pop(self.car.profile, None)
        self.diff.setText(changes_text(diff) or "Совпадает с текущей конфигурацией.")
        self.extras.setText(
            "   ·   ".join(
                instruments(
                    self.win.trip.record, self.win.seconds, self.target.settings
                )
            )
            or "Дополнительные приборы выключены."
        )

    def cancel(self):
        self.win.drafts.pop(self.car.profile, None)
        self.win.redraw()

    def apply(self, target, action):
        if target is None:
            raise ValueError("Предыдущей версии пока нет.")
        changes = changes_text(compare(self.current, target))
        if not changes:
            self.win.notify("Эти настройки уже применены.")
        elif confirm(
            self,
            "Применить к симулятору?",
            PROFILES[self.car.profile] + "\n\n" + changes,
        ):
            self.car.apply(target, action, expected=self.current)
            self.cancel()
            self.win.notify(action + ".")

    def restore(self):
        self.apply(
            self.car.copy(self.saved[self.copies.currentIndex()]["id"]),
            "Восстановлена копия",
        )

    def backup(self):
        self.car.backup()
        self.win.redraw()
        self.win.notify("Копия сохранена.")

    def load(self):
        name = W.QFileDialog.getOpenFileName(
            self, "Настройки", str(ROOT / "config-examples"), "JSON (*.json)"
        )[0]
        if name:
            self.apply(load_config(Path(name)), "Загружена копия из файла")

    def export(self):
        name = W.QFileDialog.getSaveFileName(
            self,
            "Сохранить настройки",
            f"Garage Lab-SIM-{self.car.profile}-config.json",
            "JSON (*.json)",
            options=W.QFileDialog.DontConfirmOverwrite,
        )[0]
        if name:
            save_json(Path(name), asdict(self.current))
            self.win.notify("Копия настроек сохранена в JSON.")

    def history(self):
        text = "\n\n".join(
            f"{stamp(t)}    {a}\n{changes_text(diff)}"
            for t, a, diff in self.car.events()
        )
        details(
            self,
            "Журнал изменений",
            PROFILES[self.car.profile]
            + " · Симулятор\n\n"
            + (text or "Изменений пока нет."),
        )


class Firmware(W.QWidget):
    def __init__(self, w):
        super().__init__()
        body = column(
            label("Виртуальные блоки  ·  Только просмотр", "heading", True),
            label(
                "Все номера и версии вымышлены. Настройки не меняют версию программы блока.",
                "muted",
                True,
            ),
            gap=13,
        )
        for name, code, version, description in modules(w.car.config()):
            body.addWidget(
                card(
                    responsive(
                        w,
                        label(name, "heading"),
                        None,
                        label("Версия " + version, "badge"),
                    ),
                    label(code),
                    label(description, "muted", True),
                )
            )
        body.addStretch()
        self.setLayout(body)


class Reports(W.QWidget):
    def __init__(self, w):
        super().__init__()
        self.win = w
        self.options = []
        self.selectors = []
        self.report = None
        active = -1
        for trip in w.car.trips():
            name = SCENES[trip["scenario"]]
            if trip["id"] == w.trip.id:
                active = len(self.options)
            if trip["origin"] == "import":
                name = f"Импорт № {trip['id']} · {name} · {trip['filename']}"
            self.options.append((name, trip["id"], None))
        for shot in w.car.snapshots():
            self.options.append(
                (
                    f"Снимок № {shot['id']} · {clock(shot['seconds'])} · {SCENES[shot['scenario']]}",
                    shot["trip"],
                    shot["seconds"],
                )
            )
        pair = column()
        for n, title in enumerate(("А   Сначала", "Б   Затем")):
            choice = combo(
                [o[0] for o in self.options],
                active if n == 0 else -1,
                "Выберите поездку или снимок",
            )
            moment = combo([clock(t) for t in TIMES], TIMES.index(w.seconds))
            choice.setAccessibleName(title + " · поездка")
            moment.setAccessibleName(title + " · время")
            moment.setEnabled(n == 0)
            moment.setMinimumWidth(103)
            self.selectors.append((choice, moment))
            choice.activated.connect(lambda _, i=n: self.select(i))
            moment.activated.connect(self.refresh)
            side = label(title, "badge")
            side.setFixedWidth(110)
            pair.addLayout(responsive(w, side, (choice, 1), moment))
        self.swap_button = btn("Поменять", self.swap)
        self.audience = combo(AUDIENCES.values())
        self.audience.setAccessibleName("Получатель отчёта")
        self.audience.setMinimumWidth(190)
        self.audience.activated.connect(self.refresh)
        self.save = btn("Сохранить HTML", self.export, True)
        self.overview = label("", "heading", True)
        self.results = table(("Проверка", "А", "Б"), height=235)
        self.preview = text_area(116)
        self.setLayout(
            column(
                card(responsive(w, pair, self.swap_button)),
                responsive(
                    w,
                    self.audience,
                    label("Печать и PDF через браузер", "muted"),
                    None,
                    self.save,
                ),
                self.overview,
                self.results,
                (self.preview, 1),
                gap=14,
            )
        )
        self.refresh()

    def select(self, i):
        choice, moment = self.selectors[i]
        _, trip, sec = self.options[choice.currentIndex()]
        if sec is None:
            sec = self.win.car.trip(trip).record.selected_s
        moment.setCurrentIndex(TIMES.index(sec))
        moment.setEnabled(True)
        self.refresh()

    def swap(self):
        for a, b in zip(*self.selectors):
            i, j = a.currentIndex(), b.currentIndex()
            a.setCurrentIndex(j)
            b.setCurrentIndex(i)
        self.refresh()

    def refresh(self):
        self.report = None
        self.results.hide()
        self.overview.hide()
        ready = self.selectors[1][0].currentIndex() >= 0
        self.swap_button.setEnabled(ready)
        self.save.setEnabled(False)
        if not ready:
            self.preview.setPlainText(
                "В строке Б выберите вторую запись этой машины.\n\nСравните «Ожидающий код» и «Сохранённый код» на 05:00."
            )
            return
        selected = [
            (self.options[c.currentIndex()][1], TIMES[t.currentIndex()])
            for c, t in self.selectors
        ]
        if selected[0] == selected[1]:
            self.preview.setPlainText(
                "Выберите другую поездку или другую отметку времени."
            )
            return
        a, b = [observe(self.win.car.trip(key), sec) for key, sec in selected]
        self.report = r = compare_sessions(
            a,
            b,
            same_trip=selected[0][0] == selected[1][0],
            reminders=self.win.car.reminders(),
        )
        self.save.setEnabled(True)
        technical = self.audience.currentIndex() == 1
        self.overview.setText(conclusion(r))
        self.overview.show()
        lines = []
        if r.same_trip:
            lines.append("Две отметки одной поездки")
        lines.extend(c.code + "   " + change_text(c) for c in r.changes)
        heads = [
            "Проверка",
            f"А   {clock(a.frame.seconds)}",
            f"Б   {clock(b.frame.seconds)}",
        ]
        if not technical:
            heads.append("Изменение")
        self.results.setColumnCount(len(heads))
        self.results.setHorizontalHeaderLabels(heads)
        rows = []
        for i, (before, after) in enumerate(zip(a.frame.readings, b.frame.readings)):
            cells = [NAMES[before.q], result(before), result(after)]
            if technical:
                cells[0] = f"{before.q}   {cells[0]}"
                for j, reading in enumerate((before, after), 1):
                    cells[j] += f"\n{reading.status} · {response(reading)}"
            else:
                cells.append(delta(before, after) if i < 3 else "")
            rows.append(cells)
        entries(self.results, rows)
        self.results.verticalHeader().setDefaultSectionSize(50 if technical else 32)
        self.results.setFixedHeight(345 if technical else 235)
        self.results.show()
        if technical:
            lines.extend(
                f"Стоп-кадр {side} · {o.freeze}"
                for side, o in (("А", a), ("Б", b))
                if o.freeze
            )
        if r.unavailable:
            lines.extend(["\nНедоступные проверки", *r.unavailable])
        lines.extend(
            [
                "\nЧто обсудить с мастером",
                discussion(r),
                "\nБлижайшее обслуживание",
                r.maintenance,
            ]
        )
        self.preview.setPlainText("\n".join(lines))

    def export(self):
        if self.report:
            audience = tuple(AUDIENCES)[self.audience.currentIndex()]
            name = W.QFileDialog.getSaveFileName(
                self,
                "Сохранить отчёт",
                f"Garage Lab-SIM-{self.win.car.profile}-{audience}.html",
                "HTML (*.html)",
                options=W.QFileDialog.DontConfirmOverwrite,
            )[0]
            if name:
                save_report(self.report, audience, Path(name))
                self.win.notify("Учебный отчёт сохранён.")
