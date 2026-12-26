"""Поиск по локальной справке. Контекст — только уже разобранный результат."""

from PySide6 import QtCore as C, QtWidgets as W
from garage.codes import CODE, catalog, normalize
from .design import column, row
from .dialogs import Dialog, paragraph, separator, notice, frame
from .history_view import background
from .overview import Entry
from .widgets import Button, widget


def lookup_button(win, result=None):
    def show():
        if not win.sheet:
            Codebook(win, result)

    return Button("codebook", "Справочник кодов", "list", show)


class Codebook(Dialog):
    PAGE = 12

    def __init__(self, win, result):
        super().__init__(win, "Справочник кодов", wide=True)
        self.result = result
        self.entries = ()
        self.query = W.QLineEdit()
        self.query.setObjectName("codeQuery")
        self.query.setMaxLength(150)
        self.query.setClearButtonEnabled(True)
        clear = self.query.findChild(W.QToolButton)
        if clear:
            clear.setMinimumSize(24, 24)
            clear.setAccessibleName("Очистить поиск")
        self.query.setAccessibleName("Код или часть описания")
        self.query.setPlaceholderText("Код или текст, например P0301 или пропуски")
        self.query.setMinimumWidth(0)
        self.query.setFixedHeight(43)
        self.state = paragraph("Открываем локальный справочник…")
        self.state.setObjectName("codeStatus")
        controls = column(self.query, self.state, gap=9)
        controls.setContentsMargins(self.pad, 16, self.pad, 0)
        self.layout().insertLayout(2, controls)
        self.timer = C.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.search)
        self.query.textChanged.connect(self.changed)
        self.query.returnPressed.connect(self.enter)
        self.book = None
        self.present(column(), 690)
        self.query.setFocus(C.Qt.TabFocusReason)
        background(self, catalog, self.loaded)

    def loaded(self, book, error):
        if self.win.sheet is self:
            self.book = book
            self.search()

    def changed(self):
        self.entries = ()
        self.area.widget().setEnabled(False)
        self.timer.start(110)

    def enter(self):
        if self.timer.isActive():
            self.search()
        if self.entries:
            self.card(self.entries[0])

    def display(self, layout, status):
        self.state.setText(self.book.warning or status)
        self.state.setStyleSheet(
            "font-size:13px;color:"
            + (self.theme.amber if self.book.warning else self.theme.sub)
        )
        layout.addStretch()
        layout.setContentsMargins(self.pad, 12, self.pad, self.pad)
        content = widget(layout)
        self.area.setWidget(content)
        content.setAutoFillBackground(False)
        self.area.verticalScrollBar().setValue(0)

    def search(self, offset=0):
        self.timer.stop()
        if self.book is None:
            return
        self.offset = offset
        text = self.query.text()
        needle = normalize(text)
        if CODE.fullmatch(needle.upper()):
            self.entries = ()
            self.card(self.book.resolve(needle), direct=True)
            return
        body = column(gap=0)
        page = self.book.search(text, self.PAGE + 1, offset)
        self.entries = page[: self.PAGE]
        if not page:
            count = f"{len(self.book.entries):,}".replace(",", " ")
            body.addWidget(
                paragraph(
                    "Введите хотя бы два символа."
                    if len(needle) < 2
                    else "Совпадений нет. Попробуйте часть слова или точный код.",
                    15,
                    "text",
                )
            )
            body.addSpacing(15)
            for title, query in (
                ("Пропуски воспламенения", "пропуски"),
                ("Датчики кислорода", "кислород"),
                ("Связь с блоками", "нет связи"),
            ):
                body.addWidget(
                    Button(
                        "example:" + query,
                        title,
                        "right",
                        lambda q=query: self.query.setText(q),
                        mode="link",
                    )
                )
            self.display(
                body, f"Справка · {count} записей · поиск без подключения к автомобилю"
            )
            return
        for n, entry in enumerate(self.entries):
            body.addWidget(
                Entry(
                    self.win.metrics,
                    self.inner - 12,
                    "found:" + entry.code,
                    entry.title,
                    entry.scope + " · " + entry.source,
                    "",
                    "sky",
                    lambda e=entry: self.card(e),
                    code=entry.code,
                    divider=bool(n),
                    top=13,
                    bottom=13,
                )
            )
        more = len(page) > self.PAGE
        if offset or more:
            prev = Button(
                "previousCodes",
                "Назад",
                "back",
                lambda: self.search(offset - self.PAGE),
            )
            prev.setEnabled(offset > 0)
            nxt = Button(
                "nextCodes", "Далее", "right", lambda: self.search(offset + self.PAGE)
            )
            nxt.setEnabled(more)
            body.addLayout(row(prev, None, nxt))
        self.display(
            body,
            f"Справка · результаты {offset + 1}–{offset + len(self.entries)} · выберите код",
        )
        if offset:
            self.area.widget().findChild(W.QAbstractButton).setFocus()

    def card(self, entry, direct=False):
        self.entries = ()
        body = column(gap=13)
        if not direct:
            body.addWidget(
                Button(
                    "codeBack",
                    "К результатам",
                    "back",
                    lambda: self.search(self.offset),
                    mode="link",
                    height=32,
                )
            )
        badge = paragraph(entry.code, 19, "text")
        badge.setStyleSheet(f"font-size:19px;font-weight:700;color:{self.theme.sky}")
        title = paragraph(entry.title, 17, "text")
        title.setStyleSheet("font-size:17px;font-weight:700")
        title.setTextInteractionFlags(
            C.Qt.TextSelectableByMouse | C.Qt.TextSelectableByKeyboard
        )
        body.addLayout(
            column(badge, title) if self.narrow else row(badge, (title, 1), gap=15)
        )
        found = []
        if self.result:
            found = [i for i in self.result.issues if i.code == entry.code]
            if found:
                facts = column(paragraph("Обнаружено в этой проверке", 14, "text"))
                for i in found:
                    facts.addWidget(paragraph(i.address + " · " + i.group, 14, "text"))
                    if i.freeze:
                        facts.addWidget(paragraph("Стоп-кадр № 0 · " + i.freeze))
                    if i.saved:
                        facts.addWidget(paragraph(i.provenance))
                body.addWidget(frame(facts))
            else:
                body.addWidget(
                    notice(self.theme, self.result.absent(entry.code), "sky", "info")
                )
        body.addWidget(separator())
        body.addWidget(paragraph(entry.reference or entry.scope))
        if entry.detail and (found or entry.kind == "unknown"):
            body.addWidget(paragraph(entry.detail, 14, "text"))
        body.addWidget(paragraph(entry.checks, 14, "text"))
        if entry.kind in ("general", "manufacturer"):
            heading = paragraph("Что уточнить в сервисе", 14, "text")
            heading.setStyleSheet("font-weight:700;font-size:14px")
            body.addWidget(heading)
            body.addWidget(paragraph(entry.question, 14))
        if entry.alternative:
            body.addWidget(paragraph("Также в " + entry.alternative))
        self.display(body, "Текущая справка · поиск не меняет результаты диагностики")
        if not direct:
            self.area.widget().findChild(W.QAbstractButton).setFocus()
