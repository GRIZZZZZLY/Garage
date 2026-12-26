"""Встроенные описания, карточки и просмотр ранее прочитанных версий."""

import json
from pathlib import Path
from dataclasses import replace
from PySide6 import QtWidgets as W
from garage import catalog as m
from garage.usb import UsbError
from garage.review import eligible, private
from .design import column, row, CheckBox
from .widgets import Button
from .dialogs import Dialog, paragraph, select, frame, separator
from .section import save_file, panel, session_title
from .review import choices


def launch(win):
    return Button(
        "catalog",
        "Каталог и адаптеры",
        "list",
        lambda: CatalogDialog(win) if not win.sheet else None,
    )


def owner_info(win, root, item, records):
    body = panel(win, root, "Ответившие адреса · " + item.display_date, True)
    options = {x.session_id: x for x in records if eligible(x, item)}
    pick = select(
        "oldVersions",
        {
            None: "Выберите запись для сравнения версий",
            **{k: session_title(x) for k, x in options.items()},
        },
        None,
        "Версии в предыдущем сеансе",
    )
    pick.setVisible(bool(options))
    if not options:
        body.addWidget(paragraph("Нет предыдущей сопоставимой проверки."))
    body.addWidget(pick)
    report = paragraph("", 14, "text")
    report.setObjectName("inventory")

    def update():
        lines = []
        for addr, old, new, status in m.inventory(
            item, options.get(pick.currentData())
        ):
            lines.append(
                f"{addr} · ПО {old} → {new} · {status}"
                if pick.currentData()
                else f"{addr} · ПО · {new}"
            )
        report.setText(private("\n".join(lines)))

    pick.currentIndexChanged.connect(update)
    update()
    body.addWidget(report)
    for block in item.result.blocks:

        def detail(address=block.address):
            version = private(dict(item.versions).get(address, "")) or "не получена"
            win.show_sheet(
                f"Ответ {address}",
                f"Адрес ответа · {address}\nАппаратная ревизия · неизвестна\nВерсия ПО · {version}\nМарочные функции · неизвестно. Для этой машины нет подтверждённого описания.",
            )

        body.addWidget(
            Button(
                "version:" + block.address,
                "Ответ " + block.address + " · подробнее",
                "chip",
                detail,
                mode="link",
                height=32,
            )
        )
    body.addWidget(
        paragraph(
            "Адрес сам по себе не подтверждает тип блока или его замену. Неизвестные версии не совпадают автоматически."
        )
    )

    def preview():
        dlg = Dialog(win, "Обезличенные сведения", wide=True)
        text = json.dumps(m.anonymous(item), ensure_ascii=False, indent=2)
        content = column(
            paragraph("Только протокол, адреса и состояние групп. Отправки нет."),
            paragraph(text, 13, "text"),
        )
        content.addWidget(
            Button(
                "saveAnonymous",
                "Сохранить JSON",
                "save",
                lambda: save_file(
                    win,
                    "Garage Lab-blocks.json",
                    lambda path: path.write_text(text, encoding="utf-8"),
                ),
            )
        )
        dlg.present(content, 640)

    body.addWidget(
        Button("technical", "Посмотреть обезличенный отчёт", "file", preview)
    )


LABELS = {
    "s1": "LAB-BODY · S1",
    "s2": "LAB-BODY · S2",
    "equipment": "S1 · оборудование не подтверждено",
    "incomplete": "LAB-BODY · версия неизвестна",
    "old": "Kalina I · K-Line без VIN",
    "can": "Kalina II · CAN",
    "generic": "Только общий OBD-II",
    "ambiguous": "Kalina · семейство не определено",
    "no": "Logan · блок не ответил",
    "replaced": "Logan · изменена ревизия",
    "conflict": "Logan · конфликт данных",
}
LINKS = {
    "all": ("USB · CAN и K-Line", m.Link()),
    "can": ("USB · только CAN", m.Link(buses=("CAN",))),
    "other": ("USB · нет протокола 5", m.Link(protocols=("6",))),
    "spp": ("Bluetooth Classic · модель", m.Link("spp")),
    "ble": ("Bluetooth LE · модель", m.Link("ble")),
}
STUDIES = {
    "off": "Значение выключено",
    "on": "Значение включено",
    "silent": "Блок не отвечает",
    "unknown": "Неизвестное поле",
    "changed": "Версия изменилась перед чтением",
}


class CatalogDialog(Dialog):
    def __init__(self, win):
        super().__init__(win, "Каталог и адаптеры", wide=True)
        self.lib = m.Library(Path(win.settings.fileName()).with_name("catalog.sqlite3"))
        self.models = m.examples()
        self.pending = None
        self.line = column if self.inner < 510 else row
        body = column(gap=12)
        self.caption = paragraph("", 15, "text")
        self.caption.setObjectName("activeCatalog")
        self.tabs = select(
            "catalogTab",
            {
                "list": "Состав и обновление",
                "models": "Учебные исполнения · без связи с машиной",
                "matrix": "Адаптеры и протоколы",
            },
            "list",
            "Раздел каталога",
        )
        self.status = paragraph("", 14, "hot")
        self.status.setObjectName("catalogStatus")
        self.status.hide()
        body.addWidget(self.tabs)
        body.addWidget(self.caption)
        body.addWidget(self.status)
        self.description = paragraph("", 14, "text")
        self.preview = paragraph("", 13, "text")
        self.install = Button(
            "installCatalog", "Посмотреть обновление", "list", self.prepare
        )
        self.remove = Button(
            "removeCatalog", "Вернуться к А", "reset", lambda: self.prepare(False)
        )
        self.commit = Button(
            "applyCatalog", "Применить изменения", "check", self.apply, mode="prime"
        )
        self.go = Button(
            "tryModel",
            "Открыть учебные исполнения",
            "flask",
            lambda: self.tabs.setCurrentIndex(1),
        )
        self.list_panel = frame(
            column(
                paragraph(
                    "Общий OBD-II доступен независимо от каталога. Дополнительные описания этой сборки действуют только в учебных примерах. Они не добавляют команд адаптеру.",
                    14,
                    "text",
                ),
                self.description,
                self.line(self.install, self.remove),
                self.preview,
                self.commit,
                self.go,
            )
        )
        body.addWidget(self.list_panel)
        matrix = column(
            paragraph(
                "Проверено на модели. Совместимость реальных устройств не подтверждена. Ответ адаптера на ATI не подтверждает поддержку линии.",
                14,
                "text",
            )
        )
        for adapter, channel, protocol, action, result, evidence in m.MATRIX:
            matrix.addWidget(separator())
            matrix.addWidget(
                paragraph(f"{adapter} · {channel} · {protocol}", 14, "text")
            )
            matrix.addWidget(paragraph(f"{action} · {result}\n{evidence}"))
        matrix.addWidget(separator())
        matrix.addWidget(
            paragraph("Проверки на машинах · 0 подтверждённых сочетаний", 15, "text")
        )
        matrix.addWidget(
            paragraph(
                "Для каждого варианта ещё нужны исполнение USB ELM327, драйвер, версия Windows, двигатель и номер ПО блока. Показания, коды, стоп-кадр и самотесты требуют сверки с независимым прибором."
            )
        )
        for name in ("Renault Logan II", "Lada Kalina I и II", "Третья марка"):
            matrix.addWidget(
                paragraph(
                    name
                    + " · CAN и K-Line по отдельности · не проверено. Линия и исполнение пока неизвестны."
                )
            )
        self.matrix = frame(matrix)
        body.addWidget(self.matrix)
        self.model = select(
            "unit",
            {k: LABELS.get(k, v.title) for k, v in self.models.items()},
            "s1",
            "Учебный блок",
        )
        self.link = select(
            "modelChannel", {k: v[0] for k, v in LINKS.items()}, "all", "Модель канала"
        )
        self.filter = select(
            "cardState",
            {"": "Все состояния", **{v: v for v in m.STATES}},
            "",
            "Состояние",
        )
        self.system = select("cardSystem", {"": "Все системы"}, "", "Система")
        self.query = W.QLineEdit()
        self.query.setAccessibleName("Поиск по названию, адресу или источнику")
        self.query.setPlaceholderText("Название, адрес или источник")
        self.query.setClearButtonEnabled(True)
        self.query.setMinimumHeight(40)
        self.cards = column()
        self.delta = paragraph("")
        self.info = paragraph("", 13, "sky")
        self.info.setObjectName("catalogNotice")
        self.case = select("observation", STUDIES, "off", "Условие перед чтением")
        self.consent = CheckBox("Разрешаю одно учебное чтение")
        self.consent.setObjectName("consentModel")
        self.read = Button(
            "readModel", "Прочитать на модели", "check", self.read_once, mode="prime"
        )
        self.read_box = frame(column(self.case, self.consent, self.read), pad=10)
        self.first = select("snapA", {None: "Снимок"}, None, "Первый снимок")
        self.last = select("snapB", {None: "Сравнить с…"}, None, "Второй снимок")
        self.details = paragraph("", 14, "text")
        self.details.setObjectName("snapshot")
        self.export = Button(
            "saveSnapshot", "Сохранить снимок", "save", self.save_snapshot
        )
        self.history = frame(
            column(
                paragraph("История учебных чтений", 15, "text"),
                self.line(self.first, self.last),
                self.details,
                self.export,
            )
        )
        self.compare = Button(
            "changes", "Что изменилось", "list", self.compare_versions
        )
        self.study = frame(
            column(
                paragraph("Учебные данные · Проверено на модели", 14, "text"),
                self.line((self.model, 3), (self.link, 2)),
                self.info,
                self.line(self.system, self.filter),
                self.query,
                self.cards,
                self.compare,
                self.delta,
                self.read_box,
                self.history,
                gap=10,
            ),
            pad=12,
        )
        body.addWidget(self.study)
        self.tabs.currentIndexChanged.connect(self.refresh)
        self.model.currentIndexChanged.connect(self.refresh)
        self.link.currentIndexChanged.connect(self.refresh)
        self.filter.currentIndexChanged.connect(self.render)
        self.system.currentIndexChanged.connect(self.render)
        self.query.textChanged.connect(self.render)
        self.consent.toggled.connect(self.read.setEnabled)
        self.case.currentIndexChanged.connect(lambda: self.consent.setChecked(False))
        self.first.currentIndexChanged.connect(self.preview_snapshot)
        self.last.currentIndexChanged.connect(self.preview_snapshot)
        body.addStretch()
        self.refresh()
        self.present(body, 890)

    def prepare(self, update=True):
        try:
            self.raw = m.bundled() if update else None
            self.pending = m.parse(self.raw) if update else m.Package()
        except UsbError as exc:
            self.status.show()
            self.status.setText(str(exc))
            self.commit.hide()
            return
        pkg = self.pending
        rows = pkg.rows if update else self.active.rows
        text = [
            f"Каталог {self.active.version} → {pkg.version} · {pkg.source} · {pkg.license}",
            f"Совместимость · Garage Lab {m.__version__} · сверено со встроенной копией"
            if update
            else "Описания будут отключены. История сохранится.",
        ]
        text.extend(
            f"{d['make']} {d['model']} {d['generation']} · {d['family']} {d['software']} · {d['title']} · {d['test']}"
            for d in rows
        )
        self.preview.show()
        self.preview.setText("\n".join(text))
        self.commit.setText("Установить каталог Б" if update else "Отключить описания")
        self.commit.show()

    def apply(self):
        try:
            if self.pending is None:
                return
            if self.raw is not None:
                self.lib.install(self.raw)
            else:
                self.lib.rollback()
            self.refresh()
        except UsbError as exc:
            self.status.show()
            self.status.setText(str(exc))

    def refresh(self):
        self.pending = None
        self.status.clear()
        self.status.hide()
        self.info.clear()
        self.info.hide()
        self.preview.clear()
        self.preview.hide()
        self.delta.clear()
        self.delta.hide()
        self.commit.hide()
        self.consent.setChecked(False)
        self.read.setEnabled(False)
        self.read_box.hide()
        self.history.hide()
        tab = self.tabs.currentData()
        self.matrix.setVisible(tab == "matrix")
        self.study.setVisible(tab == "models")
        self.list_panel.setVisible(tab == "list")
        self.unit = self.models[self.model.currentData()]
        self.channel = LINKS[self.link.currentData()][1]
        self.active = m.Package()
        self.snapshots = {}
        broken = False
        try:
            self.active = self.lib.current()
            if tab == "models":
                self.snapshots = self.lib.history(self.unit)
                self.info.setText(self.lib.notice(self.unit))
                self.info.setVisible(bool(self.info.text()))
        except UsbError as exc:
            broken = True
            self.status.show()
            self.status.setText(str(exc))
        self.caption.setText(
            "Базовый OBD-II · "
            + ("Каталог недоступен" if broken else "Каталог " + self.active.version)
        )
        self.description.setText(
            f"{self.active.source} · {self.active.license}\nДополнительных описаний · {len(self.active.rows)}\nДоступны только данные из этой сборки. Обновление выполняется локально."
        )
        self.install.setVisible(broken or self.active.version == m.BASE)
        self.remove.setVisible(broken or self.active.version == m.CURRENT)
        if tab != "models":
            return
        cases = dict(STUDIES)
        if self.model.currentData() == "logan":
            cases["partial"] = "Два блока · двигатель выключил индикатор, панель молчит"
        choices(self.case, cases, self.case.currentData())
        self.rows = m.cards(
            self.active,
            self.unit,
            self.channel,
            next(iter(self.snapshots.values()), None),
        )
        choices(
            self.system,
            {"": "Все системы", **{r.system: r.system for r in self.rows}},
            "",
        )
        self.query.blockSignals(True)
        self.query.clear()
        self.query.blockSignals(False)
        choices(self.filter, {"": "Все состояния", **{v: v for v in m.STATES}}, "")
        self.render()
        if self.snapshots:
            labels = {n: f"№ {n} · " + s["date"] for n, s in self.snapshots.items()}
            choices(self.first, labels, next(iter(labels)))
            choices(self.last, {None: "Сравнить с…", **labels}, None)
            self.preview_snapshot()
            self.history.show()

    def render(self):
        while self.cards.count():
            w = self.cards.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        shown = []
        for card in self.rows:
            if (
                self.system.currentData() not in ("", card.system)
                or self.filter.currentData() not in ("", card.state)
                or self.query.text().casefold()
                not in (
                    card.title
                    + " "
                    + card.evidence
                    + " "
                    + card.system
                    + " "
                    + card.availability
                    + " "
                    + card.result
                ).casefold()
            ):
                continue
            shown.append(card)
            box = frame(
                column(
                    paragraph(card.system + " · " + card.title, 15, "text"),
                    paragraph(card.availability + " · " + card.result, 15, "sky"),
                    paragraph(card.evidence),
                ),
                pad=12,
            )
            box.setAccessibleName(card.title)
            self.cards.addWidget(box)
        if not shown:
            self.cards.addWidget(paragraph("По этим условиям ничего не найдено."))
        self.consent.setChecked(False)
        self.read_box.setVisible(
            len(shown) == len(self.rows)
            and all(c.readable for c in shown)
            and len({c.system for c in shown}) == 1
        )

    def compare_versions(self):
        self.delta.show()
        try:
            lines = m.changes(m.Package(), m.parse(m.bundled()), self.unit)
            self.delta.setText(
                "А → Б · "
                + ("\n".join(lines) or "Точных новых описаний нет.")
                + "\nИзменились сведения в каталоге. Оснащение машины проверяется отдельно."
            )
        except UsbError as exc:
            self.delta.setText(str(exc))

    def read_once(self):
        consent = self.consent.isChecked()
        self.consent.setChecked(False)
        case = self.case.currentData()

        def identify():
            return (
                replace(self.unit, software="другое")
                if case == "changed"
                else self.unit
            )

        try:
            result = m.read_model(
                self.active,
                self.unit,
                self.channel,
                consent,
                identify,
                lambda key: {
                    "on": True,
                    "off": False,
                    "partial": False,
                    "silent": None,
                    "unknown": "?",
                }[case],
            )
            if case == "partial":
                second = self.models["cluster"]
                missing = m.read_model(
                    self.active,
                    second,
                    self.channel,
                    consent,
                    lambda: second,
                    lambda key: None,
                )
                self.lib.save(result, missing)
                self.refresh()
                self.rows.extend(m.cards(self.active, second, self.channel, missing))
                choices(
                    self.system,
                    {"": "Все системы", **{r.system: r.system for r in self.rows}},
                    "",
                )
                self.render()
                self.read_box.hide()
                self.info.setText(
                    "Два блока · снимки сохранены отдельно. Для нового чтения выберите исполнение."
                )
                self.info.show()
            else:
                self.lib.save(result)
                self.refresh()
            self.area.verticalScrollBar().setValue(0)
        except UsbError as exc:
            self.status.show()
            self.status.setText(str(exc))
            self.area.verticalScrollBar().setValue(0)

    def preview_snapshot(self):
        n1, n2 = self.first.currentData(), self.last.currentData()
        text = m.snapshot_text(self.snapshots[n1])
        if n2 is not None:
            if n2 == n1:
                text += "\nВыберите другой снимок."
            else:
                other = self.snapshots[n2]
                text += (
                    "\n\n"
                    + m.snapshot_text(other)
                    + "\n"
                    + m.compare_snapshots(self.snapshots[n1], other)
                )
        self.details.setText(text)

    def save_snapshot(self):
        data = m.snapshot_text(self.snapshots[self.first.currentData()])
        save_file(
            self.win,
            m.LABEL + ".txt",
            lambda path: path.write_text(data, encoding="utf-8"),
        )
