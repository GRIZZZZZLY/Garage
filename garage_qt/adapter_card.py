"""Одна карточка для мастера и результатов. Просмотр не запрашивает порты."""

import sqlite3
from datetime import datetime

from PySide6 import QtCore as C
from PySide6 import QtWidgets as W

from garage import adapter_check as check
from garage import adapter_report as report
from garage import adapter_store as store
from garage.diagnostic_log import LABEL
from garage.usb import UsbError

from .design import column, confirm, row, text_area
from .dialogs import Dialog, expand, frame, notice, paragraph, select
from .widgets import Button, widget

_ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    OverflowError,
    RecursionError,
    sqlite3.Error,
    OSError,
    UsbError,
)
_HINT = "Некоторым адаптерам нужно питание от разъёма автомобиля. Ручной HS/MS обычно выбирает одну из двух пар CAN. K-Line идёт отдельно. Сверьтесь с инструкцией до начала проверки. Во время обмена тумблер не трогайте."


def shortcut(win):
    return Button("myAdapter", "Мой адаптер", "plug", lambda: AdapterCard(win))


def stamp(item):
    return (
        datetime.fromisoformat(item.date).strftime("%d.%m.%Y  %H:%M:%S")
        + "  ·  "
        + check.MODES[item.mode]
        + (f"  ·  № {item.sid}" if item.sid else "")
    )


class AdapterCard(Dialog):
    def __init__(self, win, master=None):
        super().__init__(win, "Мой адаптер", wide=True)
        self.master = master
        self.source = "model" if getattr(win, "adapter_model", False) else "usb"
        if master:
            master.hide()
            self.finished.connect(master.show)
        self.message = paragraph("", 13, "hot")
        self.content = W.QWidget()
        self.body = column(self.message, self.content, gap=6)
        self.message.hide()
        self.offline = win.in_demo or (not master and win.selection.origin == "file")
        if self.offline:
            self.body.addWidget(
                notice(
                    win.theme,
                    "Демонстрация · учебные данные. Сведения USB здесь недоступны. Выйдите из демо, чтобы посмотреть свои проверки."
                    if win.in_demo
                    else "Открыта запись из файла. Её нельзя связать с проверкой USB.",
                    "sky",
                    "info",
                )
            )
            self.present(self.body, 245)
            return
        try:
            self.items = store.history(self.source)
        except _ERRORS:
            self.items = []
            self.warn("Снимки недоступны. Проверьте папку данных.")
        self.volatile = getattr(master, "last_check", None)
        if self.volatile is not None and not getattr(self.volatile, "saved", False):
            self.items.insert(0, store.ref(self.volatile))
            self.warn("Снимок не сохранён. До закрытия мастера доступен просмотр.")
        self.selector = None
        if self.items:
            index = 0
            if master is None and win.selection.sid:
                target = next(
                    (i for i, r in enumerate(self.items) if r.sid == win.selection.sid),
                    None,
                )
                if target is None:
                    self.warn(
                        "Для открытого сеанса нет снимка. Его показатели неизвестны. Ниже другие проверки."
                    )
                else:
                    index = target
            labels = {
                i: ("Последняя проверка  ·  " if not i else "") + stamp(item)
                for i, item in enumerate(self.items)
            }
            self.selector = select(
                "checkHistory", labels, index, "Снимок проверки адаптера"
            )
            self.selector.setMinimumWidth(0)
            self.selector.setSizeAdjustPolicy(
                W.QComboBox.AdjustToMinimumContentsLengthWithIcon
            )
            self.selector.currentIndexChanged.connect(self.render)
            self.body.insertWidget(0, self.selector)
        self.render()
        self.present(self.body, 805 if self.items else 505)

    def warn(self, s):
        self.message.setText(s)
        self.message.show()

    def mode_changed(self):
        if not self.offline:
            self.render()

    def button(self, key, title, icon, fn):
        b = expand(Button(key, title, icon, fn))
        self.actions[key] = b
        return b

    def render(self, *_):
        body = column(gap=12)
        old = self.content
        self.content = widget(body)
        self.body.replaceWidget(old, self.content)
        old.hide()
        old.deleteLater()
        self.current = None
        if self.selector:
            index = self.selector.currentData()
            item = self.items[index]
            try:
                self.current = (
                    self.volatile
                    if self.volatile and store.ref(self.volatile) == item
                    else store.get(item)
                )
                store.validate(self.current)
            except _ERRORS:
                self.current = None
                self.warn("Снимок недоступен. Его содержимое скрыто.")
            if self.current:
                self.summary(body, self.current)
        else:
            body.addWidget(
                paragraph(
                    "Сохранённых проверок нет. Для прежних сеансов скорость обмена неизвестна.",
                    15,
                    "text",
                )
            )
        if self.master:
            b = self.button(
                "inspectAdapter",
                "Проверить сведения адаптера",
                "plug",
                lambda: self.choose(self.master.inspect),
            )
            b.setEnabled(
                bool(self.master.selection())
                and self.master.context.link != "uncertain"
            )
            body.addWidget(b)
            body.addWidget(
                paragraph(
                    "Только версия, напряжение и настройка протокола. Используется текущий выбор в мастере."
                    if b.isEnabled()
                    else "Сначала выберите порт и скорость в мастере."
                )
            )
        elif not self.current:
            body.addWidget(
                self.action(
                    "openWizard",
                    "Открыть мастер диагностики",
                    "plug",
                    self.win.open_usb,
                )
            )
        if self.master or not self.current:
            body.addWidget(paragraph(_HINT))
        body.addWidget(
            paragraph(
                "По версии нельзя подтвердить подлинность микросхем, загрузчик или все возможности устройства. Каждый снимок хранится отдельно."
            )
        )
        if self.current and getattr(self.current, "saved", True):
            body.addWidget(
                self.button("forgetCheck", "Удалить снимок проверки", "x", self.forget)
            )
        body.addWidget(self.action("back", "Назад", "", lambda: None))
        self.area.verticalScrollBar().setValue(0)

    def summary(self, body, c):
        head = check.SOURCE[c.source] + f"   ·   {c.baud} бит/с   ·   8N1"
        body.addWidget(paragraph(head, 14, "text"))
        body.addWidget(
            notice(
                self.win.theme,
                report.owner(c),
                "amber" if c.outcome != "ok" else "sky",
                "info",
            )
        )
        lines = report.evidence(c)
        if c.issue:
            stopped = next(
                (e.command for e in reversed(c.events) if e.status == c.issue), ""
            )
            lines.insert(
                0,
                "Остановка · "
                + (stopped + " · " if stopped else "")
                + check.ISSUES[c.issue],
            )
        lines.extend(report.groups(c))
        if lines:
            body.addWidget(
                frame(column(*(paragraph(s, 13, "text") for s in lines), gap=5))
            )
        if c.mode == "monitor":
            if self.win.expert:
                body.addWidget(paragraph("Темп мониторинга", 16, "text"))
                body.addWidget(
                    frame(
                        column(
                            *(paragraph(s, 13, "text") for s in report.speed(c)), gap=5
                        )
                    )
                )
                self.comparison(body, c)
            body.addWidget(
                paragraph(
                    "Время обмена включает компьютер, драйвер, адаптер и ответ блока. Garage Lab дополнительно ждёт после каждого запроса. Если показания обновляются медленно, выберите меньше датчиков."
                )
            )
        details = self.button("checkDetails", "Подробнее", "file", self.toggle)
        share = self.button("checkLog", LABEL, "file", self.share)
        body.addLayout((column if self.inner < 510 else row)((details, 1), (share, 2)))
        self.more = frame(column(gap=8))
        if c.mode not in ("info", "probe"):
            self.more.layout().addWidget(
                paragraph(
                    "OK подтверждает приём команды. Линию определяем только по согласованным ответам 0100 с адресом и ATDPN."
                )
            )
        events = text_area(175)
        events.setAccessibleName("Этапы проверки и время обмена")
        events.setPlainText("\n".join(report.events(c)))
        events.setTabChangesFocus(True)
        self.more.layout().addWidget(events)
        self.more.hide()
        body.addWidget(self.more)
        if (
            c.sid
            and not self.master
            and c.source == "usb"
            and c.event("0100")
            and c.event("0100").status == "ok"
        ):
            body.addWidget(
                self.action(
                    "openSession",
                    "Открыть проверку",
                    "clock",
                    lambda: self.win.open_session(c.sid),
                )
            )

    def toggle(self):
        self.more.setVisible(self.more.isHidden())
        self.actions["checkDetails"].setText(
            "Свернуть" if self.more.isVisible() else "Подробнее"
        )
        self.actions["checkDetails"].setAccessibleName(
            self.actions["checkDetails"].text()
        )
        if self.more.isVisible():
            C.QTimer.singleShot(
                0, self, lambda: self.area.ensureWidgetVisible(self.more)
            )

    def share(self):
        from .log_preview import open_log

        try:
            open_log(self.win, entry=store.entry(self.current))
        except _ERRORS:
            self.warn("Не удалось проверить журнал. Экспорт отменён.")

    def forget(self):
        if confirm(
            self,
            "Удалить этот снимок?",
            "Диагностика автомобиля и остальные проверки сохранятся.",
        ):
            try:
                store.remove(store.ref(self.current))
            except _ERRORS:
                self.warn("Снимок не удалён. Проверьте журнал.")
                return
            if self.master and self.master.last_check == self.current:
                self.master.last_check = None
                self.master.failure_entry = None
                self.master.log_button.hide()
            self.accept()

    def comparison(self, body, c):
        options = {None: "Сравнить с другой записью…"}
        options.update(
            {
                i: stamp(x)
                for i, x in enumerate(self.items)
                if x.mode == "monitor" and x.date != c.date
            }
        )
        if len(options) == 1:
            body.addWidget(
                paragraph(
                    "Для сравнения нужна ещё одна запись той же машины в таких же условиях."
                )
            )
            return
        choice = select("compareChecks", options, None, "Второй снимок мониторинга")
        choice.setMinimumWidth(0)
        choice.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        result = paragraph("", 13, "text")
        result.hide()

        from garage import review
        from .dialogs import open_child

        def edit():
            key = choice.currentData()
            if key is None:
                return
            try:
                other = store.get(self.items[key])
                if (
                    not other
                    or not store.vehicle(c)
                    or store.vehicle(c) != store.vehicle(other)
                ):
                    raise ValueError()
                open_child(self, lambda: edit_conditions(self.win, (c, other), update))
            except _ERRORS:
                self.warn("Проверьте записи и привязку к автомобилю.")

        clarify = self.button("clarifyConditions", "Уточнить условия", "edit", edit)
        clarify.hide()

        def update():
            key = choice.currentData()
            result.setVisible(key is not None)
            clarify.hide()
            if key is None:
                result.clear()
                return
            try:
                b = store.get(self.items[key])
                if not b:
                    raise ValueError()
                first, second = store.conditions(c), store.conditions(b)
                reason = check.compare(
                    c, b, store.vehicle(c), store.vehicle(b), first, second
                )
                clarify.setVisible(
                    reason in (check.NEED_CONDITIONS, check.DIFFERENT_CONDITIONS, "")
                )
                lines = [
                    "Сравнение ограничено. " + reason
                    if reason
                    else "Условия сопоставимы.",
                    "Первый снимок · " + review.conditions(*first),
                    "Второй снимок · " + review.conditions(*second),
                    *report.speed(b),
                ]
                result.setText("\n".join(lines))
            except _ERRORS:
                result.setText("Второй снимок недоступен.")

        choice.currentIndexChanged.connect(update)
        body.addWidget(choice)
        body.addWidget(result)
        body.addWidget(clarify)


def edit_conditions(win, checks, refresh):
    from dataclasses import replace
    from garage import engine_log, history, review, review_store

    records = []
    for c in checks:
        item = history.check_from_row(engine_log.exact_session(c.sid))
        if (
            item.started != c.started
            or not item.vehicle_id
            or c.source != checks[0].source
        ):
            raise ValueError()
        records.append((item, review_store.load(item)))
    if records[0][0].vehicle_id != records[1][0].vehicle_id:
        raise ValueError()
    dlg = Dialog(win, "Уточнить условия", wide=True)
    layout = column(
        paragraph(
            "Укажите условия по памяти или по своим записям. Если не уверены, оставьте поле неизвестным."
        ),
        gap=12,
    )
    fields = []
    for index, (item, context) in enumerate(records):
        phase = select(
            f"phase{index}", review.PHASE, context.phase, "Прогрев двигателя"
        )
        mode = select(
            f"mode{index}", review.MODE, context.mode, "Режим работы двигателя"
        )
        fields.append((phase, mode))
        layout.addWidget(paragraph(stamp(store.ref(checks[index])), 15, "text"))
        layout.addLayout((column if dlg.inner < 550 else row)((phase, 1), (mode, 1)))
        if context.conditions_source == "owner":
            layout.addWidget(paragraph("Условия указаны владельцем"))
    message = paragraph(
        "Изменения сохранятся в этих двух записях. Нового опроса не будет."
    )
    layout.addWidget(message)

    def save():
        try:
            edited = []
            for (item, prior), (phase, mode) in zip(records, fields):
                if review_store.load(item) != prior:
                    raise ValueError()
                pair = phase.currentData(), mode.currentData()
                edited.append(
                    (
                        item,
                        replace(
                            prior,
                            phase=pair[0],
                            mode=pair[1],
                            conditions_source="owner" if any(pair) else "",
                        )
                        if pair != (prior.phase, prior.mode)
                        else prior,
                    )
                )
            review_store.save_many(edited)
        except _ERRORS:
            message.setText(
                "Не удалось сохранить условия. Заново откройте пару и проверьте журнал."
            )
            return
        dlg.accept()
        refresh()

    layout.addWidget(
        expand(
            Button("saveConditions", "Сохранить условия", "save", save, mode="prime")
        )
    )
    layout.addWidget(dlg.action("backConditions", "Отмена", "", lambda: None))
    dlg.present(layout, 525)
