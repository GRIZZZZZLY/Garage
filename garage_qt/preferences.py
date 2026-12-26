"""Настройки пользователя и действия с учебными данными."""

from pathlib import Path
from PySide6 import QtCore as C
from .design import CheckBox, column, row
from .dialogs import Dialog, expand, fields_style, notice, paragraph, select
from .widgets import Ink, Button, widget
from .overview import Panel
from .simulation import CASES, METHODS
from .preflight import summary


def storage(win):
    dlg = Dialog(win, "Хранение и резервная копия")
    path = paragraph(str(Path(win.settings.fileName()).parent), tone="text")
    path.setTextFormat(C.Qt.PlainText)
    path.setTextInteractionFlags(
        C.Qt.TextSelectableByMouse | C.Qt.TextSelectableByKeyboard
    )
    path.setFocusPolicy(C.Qt.StrongFocus)
    body = column(
        paragraph("Папка локальных данных и настроек"),
        path,
        paragraph(
            "Закройте Garage и скопируйте всю папку в безопасное место. Сохраните вместе базы, ключ и файлы настроек. Не публикуйте эту копию."
        ),
        paragraph(
            "Для восстановления закройте программу, переименуйте текущую папку и положите копию на её место. Проверьте историю до удаления старой папки."
        ),
        paragraph(
            "Демонстрационные проверки хранятся только в памяти и в копию не входят."
        ),
        dlg.action("done", "Закрыть", "check", lambda: None),
        gap=14,
    )
    dlg.present(body, 485)


def settings(win):
    m = win.metrics
    body = column(gap=12)
    body.setContentsMargins(m.gutter, 18, m.gutter, 16)
    body.addWidget(Ink("Настройки", 27, 34, "text", True, -1.1))
    layout = column if m.stacked else row
    display = Panel(m, "Интерфейс", name="firstPanel")
    from .owner import mode_box
    from .phone import Preview

    display.body.addWidget(paragraph("Представление · Ctrl+M"))
    display.body.addWidget(mode_box(win, "settingsMode"))
    dense = CheckBox("Компактные отступы")
    dense.setObjectName("density")
    dense.setChecked(win.dense)
    dense.toggled.connect(win.set_density)
    scales = {k: k + " %" for k in ("100", "110", "125", "150")}
    value = str(win.settings.value("uiScale", "100"))
    scale = select(
        "uiScale", scales, value if value in scales else "100", "Масштаб интерфейса"
    )
    scale.currentIndexChanged.connect(
        lambda: win.settings.setValue("uiScale", scale.currentData())
    )
    sample = paragraph("Пример текста", 14, "text")
    sample.setObjectName("scaleSample")

    def preview():
        size = round(
            14
            * int(scale.currentData())
            / int(win.initial_scale if win.initial_scale in scales else "100")
        )
        sample.setStyleSheet(
            f"font-size:{size}px;font-weight:600;color:{win.theme.amber}"
        )

    scale.currentIndexChanged.connect(preview)
    preview()
    display.body.addLayout(
        column(
            paragraph("Масштаб после перезапуска"), scale, layout(dense, sample), gap=10
        )
    )
    hardware = Panel(m, "USB ELM327")
    usb = expand(Button("settingsUsb", "Подключение по USB", "plug", win.open_usb))
    usb.setEnabled(not win.in_demo)
    hardware.body.addLayout(
        column(
            paragraph(
                "Для проверки USB сначала выйдите из демо."
                if win.in_demo
                else "Порт и разрешение на чтение выбираются вручную."
            ),
            usb,
            expand(
                Button("system", "Проверка среды", "pulse", lambda: Environment(win))
            ),
            gap=10,
        )
    )

    connection = Panel(m, "Демонстрация")
    method = select("prefMethod", METHODS, win.method, "Способ подключения в демо")
    method.currentIndexChanged.connect(lambda: win.set_method(method.currentData()))
    privacy = CheckBox("Не запрашивать VIN")
    privacy.setObjectName("privacyPref")
    privacy.setChecked(win.private)
    privacy.toggled.connect(win.set_private)
    privacy.setToolTip(
        "Показания сохраняются локально. В демо выбор машины не запоминается."
    )
    body.addLayout(layout(display, hardware, gap=14))
    connection.body.addLayout(
        column(
            paragraph("Способ связи в симуляторе"),
            method,
            expand(Button("connect", "Подключение в демо", "plug", win.wizard)),
            expand(Button("examples", "Учебные сценарии", "flask", win.choose_demo)),
            expand(
                Button(
                    "phonePreview",
                    "Экран телефона · макет",
                    "flask",
                    lambda: Preview(win),
                )
            ),
            gap=10,
        )
    )
    data = Panel(m, "Конфиденциальность и данные")
    data.body.addLayout(
        column(
            privacy,
            paragraph(privacy.toolTip()),
            paragraph(
                "История в папке data рядом с программой. Демо очищается при выходе."
            ),
            expand(
                Button(
                    "storage",
                    "Папка данных и резервная копия",
                    "info",
                    lambda: storage(win),
                )
            ),
            expand(Button("helpSettings", "Как пользоваться", "help", win.help_page)),
            expand(
                Button(
                    "resetConfirm",
                    "Сбросить демо",
                    "reset",
                    lambda: reset_dialog(win),
                    mode="danger",
                )
            ),
            gap=8,
        )
    )
    body.addLayout(layout(connection, data, gap=14))
    body.addWidget(
        Button(
            "about",
            "О программе и лицензиях",
            "info",
            win.about,
            mode="ghost",
            height=35,
            size=12,
        )
    )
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
            "«Начать диагностику» → «Найти адаптер» → «Проверить адаптер». VIN по желанию. «Считать данные» открывает результат. Демо и учебная библиотека работают отдельно.",
            "sky",
            "flask",
            92,
        )
    )
    body.addSpacing(17)

    def route(page):
        if page == "tune" and not win.in_demo:
            win.library(page)
        else:
            win.navigate(page)

    for i, (key, ic, title, sub, tone, fn) in enumerate(
        (
            (
                "disconnect",
                "plug",
                "Пройти подключение в демо",
                "USB и Bluetooth здесь имитируются. Для настоящего USB выйдите из демо и откройте настройки.",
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
