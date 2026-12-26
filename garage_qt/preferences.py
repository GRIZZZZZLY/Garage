"""Настройки пользователя и действия с учебными данными."""

from PySide6 import QtCore as C
from .design import THEMES, CheckBox, column, row
from .dialogs import Dialog, expand, fields_style, notice, paragraph, select
from .widgets import Ink, Button, Action, box, mark, text, tint, widget
from .overview import Panel
from .simulation import CASES, METHODS
from .preflight import summary


class ThemeButton(Action):
    def __init__(self, win, theme):
        self.option = theme
        super().__init__(
            "theme:" + theme.name, theme.name, lambda: win.change_theme(theme), 109
        )
        self.setCheckable(True)
        self.setChecked(win.theme == theme)

    def draw(self, p, t, w, h):
        active = self.option == t
        box(
            p,
            self.rect(),
            11,
            tint(t.amber, 0.11) if active else t.soft,
            t.amber if active or self.underMouse() else t.stroke,
        )
        option = self.option
        bg, card, accent = (
            ("#101317", "#242931", "#ffbd51"),
            ("#eff3f8", "#ffffff", "#ffbd51"),
            ("#081324", "#1b2c44", "#92c6ff"),
        )[THEMES.index(option)]
        box(p, C.QRectF(15, 10, w - 30, 62), 9, bg)
        a = (w - 56) / 4
        box(p, C.QRectF(24, 20, a, 42), 4, card)
        box(p, C.QRectF(31 + a, 20, 3 * a, 42), 4, card)
        box(p, C.QRectF(31 + a, 57, 3 * a, 5), 2, accent)
        text(p, 14, 88, option.name, t.text, 13, True)
        if active:
            mark(p, "ok", t.amber, w - 32, 88, 17)


def settings(win):
    m = win.metrics
    body = column(gap=0)
    body.setContentsMargins(m.gutter, 20 if m.compact else 24, m.gutter, 18)
    body.addWidget(Ink("Настройки", 27, 34, "text", True, -1.1))
    body.addSpacing(5)
    body.addWidget(Ink("Параметры демонстрации и локального хранения", 13, 21, "sub"))
    body.addSpacing(17)
    themes = Panel(m, "Оформление", name="firstPanel")
    themes.body.addLayout(
        (column if m.phone else row)(*(ThemeButton(win, t) for t in THEMES), gap=16)
    )
    body.addWidget(themes)
    body.addSpacing(17)
    connection = Panel(m, "Подключение")
    select_method = select("prefMethod", METHODS, win.method, "Способ по умолчанию")
    select_method.currentIndexChanged.connect(
        lambda: win.set_method(select_method.currentData())
    )
    privacy = CheckBox(
        "Не запоминать машину"
        if m.stacked
        else "Не запоминать автомобиль при новых проверках"
    )
    privacy.setObjectName("privacyPref")
    privacy.setChecked(win.private)
    privacy.setFixedHeight(20)
    privacy.toggled.connect(win.set_private)
    connection.body.addLayout(
        column(
            column(Ink("Способ по умолчанию", 13, 19, bold=True), select_method, gap=7),
            privacy,
            expand(Button("connect", "Проверить подключение", "plug", win.wizard)),
            expand(
                Button("system", "Проверка среды", "pulse", lambda: Environment(win))
            ),
            gap=17,
        )
    )
    data = Panel(m, "Учебные данные")
    data.body.addLayout(
        column(
            paragraph(
                "Сеансы демо хранятся в памяти до закрытия Garage. Настройки остаются на этом компьютере.",
                height=42,
            ),
            expand(
                Button(
                    "examples", "Демонстрационные сценарии", "flask", win.choose_demo
                )
            ),
            expand(Button("helpSettings", "Как пользоваться", "help", win.help_page)),
            expand(
                Button(
                    "resetConfirm",
                    "Вернуть начальные примеры",
                    "reset",
                    lambda: reset_dialog(win),
                    mode="danger",
                )
            ),
            gap=17,
        )
    )
    if not m.stacked:
        data.body.addStretch()
        for panel in (data, connection):
            panel.setMinimumHeight(311)
    body.addLayout((column if m.stacked else row)(connection, data, gap=16))
    body.addSpacing(20)
    footer = Ink("Только симулятор · Без доступа к автомобилю", 12, 35, "sub")
    about = Button(
        "about",
        "О программе и лицензиях",
        "info",
        win.about,
        mode="ghost",
        height=35,
        size=12,
    )
    body.addLayout(column(footer, about) if m.stacked else row(footer, about))
    body.addStretch()
    pane = widget(body, "base")
    pane.setStyleSheet(fields_style(win.theme))
    return pane


class Answer(C.QObject):
    ready = C.Signal(str)


class Check(C.QRunnable):
    def __init__(self):
        super().__init__()
        self.answer = Answer()

    def run(self):
        try:
            result = summary()
        except Exception:
            result = (
                "Проверка не завершена. Проверьте установку Garage и файлы примеров."
            )
        self.answer.ready.emit(result)


class Environment(Dialog):
    def __init__(self, win):
        super().__init__(win, "Проверка среды")
        self.body = paragraph("Проверяем локальные компоненты…", 14, "text")
        self.present(
            column(self.body, self.action("done", "Закрыть", "check", lambda: None)),
            355,
        )
        task = self.task = Check()
        task.answer.ready.connect(self.display, C.Qt.QueuedConnection)
        C.QThreadPool.globalInstance().start(task)

    @C.Slot(str)
    def display(self, value):
        if self.win.sheet is self:
            self.body.setText(value)


def reset_dialog(win):
    dlg = Dialog(win, "Вернуть исходные примеры?")
    body = column(
        notice(
            win.theme,
            "Учебные проверки и новые имена в демо будут удалены. Настройки, журнал владельца, библиотека поездок и выгруженные файлы сохранятся.",
            "hot",
            "warn",
            92,
        ),
        gap=0,
    )
    dlg.footer(body, "doReset", "Вернуть примеры", "reset", win.reset_demo, 175)
    dlg.present(body, 292 if not dlg.narrow else 402)


def cases(win):
    dlg = Dialog(win, "Демо-режим", wide=True)
    start = dlg.action("disconnect", "Экран подключения", "plug", win.disconnect_demo)
    line = row(start)
    if win.in_demo:
        leave = dlg.action("exit", "Выйти из демо", "logout", win.leave_demo)
        line = column(start, leave) if dlg.narrow else row((start, 2), (leave, 1))
    body = column(gap=0)
    body.addWidget(
        paragraph(
            "Выберите, что произойдёт при подключении. Можно сразу открыть готовый результат или пройти все шаги с самого начала.",
            height=43,
        )
    )
    body.addSpacing(16)
    body.addLayout(line)
    body.addSpacing(11)
    for i, (key, (title, sub, ic)) in enumerate(CASES.items()):
        selected = win.lab.endpoint.case == key
        tone = "amber" if key == "log" else "mint" if key in ("ok", "repair") else "sky"
        b = dlg.entry(
            "case:" + key,
            title,
            sub,
            ic,
            tone,
            lambda k=key: win.example(k),
            divider=bool(i),
            compact=True,
        )
        b.setCheckable(True)
        b.setChecked(selected)
        body.addWidget(b)
    dlg.present(body, 956)


def help_page(win):
    dlg = Dialog(win, "Как пользоваться Garage")
    body = column(gap=0)
    body.addWidget(
        notice(
            win.theme,
            "В демо все машины, идентификаторы и ответы учебные. Подключать адаптер не нужно. Для просмотра своих записей выйдите из демо и откройте историю.",
            "sky",
            "flask",
            92,
        )
    )
    body.addSpacing(17)

    def route(page):
        if page == "tune" and win.in_demo:
            win.leave_demo(page)
        else:
            win.navigate(page)

    for i, (key, ic, title, sub, tone, fn) in enumerate(
        (
            (
                "disconnect",
                "plug",
                "Пройти подключение",
                "Выберите USB или Bluetooth, подтвердите проверку адаптера и чтение.",
                "amber",
                win.disconnect_demo,
            ),
            (
                "diag",
                "diag",
                "Разобрать ошибку",
                "Откройте код, сравните стоп-кадр с текущими показаниями.",
                "amber",
                lambda: route("diag"),
            ),
            (
                "monitor",
                "chart",
                "Изучить график",
                "Выберите параметр и точку на графике.",
                "sky",
                lambda: route("monitor"),
            ),
            (
                "demo",
                "flask",
                "Проверить другие сценарии",
                "Смените автомобиль или посмотрите результат после ремонта.",
                "mint",
                win.choose_demo,
            ),
            (
                "tune",
                "sliders",
                "Изменить конфигурацию",
                "Перейдите в учебную библиотеку. Создайте копию и восстановите исходное состояние.",
                "violet",
                lambda: route("tune"),
            ),
        )
    ):
        body.addWidget(dlg.entry(key, title, sub, ic, tone, fn, divider=bool(i)))
    body.addWidget(
        paragraph(
            "На узком экране откройте «Ещё» для остальных разделов. Для возврата к исходным данным выберите «Настройки» → «Вернуть начальные примеры».",
            12,
            height=54,
        )
    )
    body.addLayout(
        row(
            dlg.action(
                "settings", "Настройки", "settings", lambda: win.navigate("settings")
            ),
            dlg.action("about", "О программе", "info", win.about),
        )
    )
    dlg.present(body, 850)


def identify(win):
    from .history_forms import assign

    assign(win, win.lab.check(win.demo.session), win.lab.cards)
