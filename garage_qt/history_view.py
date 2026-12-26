"""История в основном окне. При просмотре демо журнал владельца не читается."""

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from garage import history
from garage.usb import UsbError
from .design import column, row
from .dialogs import Dialog, fields_style, paragraph, select
from .overview import Panel, Entry
from .overview_data import number
from .widgets import Button, Ink, box, mark, measure, text, tint


class Reply(C.QObject):
    finished = C.Signal(object, str)


class Task(C.QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.reply = Reply()
        self.fn = fn

    def run(self):
        try:
            result = self.fn()
        except UsbError as exc:
            self.reply.finished.emit(None, str(exc))
        else:
            self.reply.finished.emit(result, "")


class Receiver(C.QObject):
    def __init__(self, parent, job, callback):
        super().__init__(parent)
        self.callback = callback
        job.reply.finished.connect(self.finish, C.Qt.QueuedConnection)
        C.QThreadPool.globalInstance().start(job)

    @C.Slot(object, str)
    def finish(self, value, error):
        self.callback(value, error)
        self.deleteLater()


def background(parent, fn, callback):
    Receiver(parent, Task(fn), callback)


def summary(item):
    if item.kind in ("monitor", "supported"):
        name = "Ряд измерений" if item.kind == "monitor" else "Список параметров"
        return name if item.status == "ok" else name + " · " + item.summary
    if item.origin == "demo":
        if item.status != "ok":
            return "Частичное чтение"
        if len(item.codes) == 2:
            return "2 кода"
        if len(item.codes) == 1 and item.result.issues[0].request == "07":
            return "1 ожидающий код"
    if item.result and item.origin == "journal":
        from garage.conclusion import make

        c = make(item)
        if c.partial:
            return ("Остановлено" if item.status == "cancelled" else "Частично") + (
                f" · кодов {len(c.issues)}"
                if c.issues
                else f" · групп {c.read}/{3 * len(c.blocks)}"
            )
    return item.summary


def mileage(value):
    return "Пробег не указан" if value is None else number(value) + " км"


class HistoryRow(W.QPushButton):
    def __init__(self, win, item, open_record, last=False):
        super().__init__()
        self.last = last
        self.item = item
        self.setObjectName("open:" + str(item.session_id))
        self.small = win.metrics.inner < 710
        self.codes = "  ·  ".join(item.codes)
        if item.codes:
            self.codes += "   ·   " + " / ".join(
                dict.fromkeys(i.title for i in item.result.issues)
            )
        self.sub = item.display_date
        if item.km is not None:
            self.sub += " · " + mileage(item.km)
        if item.origin != "demo":
            self.sub += f" · № {item.session_id} · USB"
            if item.vehicle_id is not None:
                self.sub += f" · Карточка {item.vehicle_id}"
        if item.binding == "manual":
            self.sub += " · Вручную"
        self.badge = summary(item)
        height = (125 if self.codes else 102) + (
            25 if self.small else -9 if last else 0
        )
        self.setStyleSheet(
            f"padding:0;border:none;min-height:{height}px;max-height:{height}px"
        )
        self.setFixedHeight(height)
        self.setCursor(C.Qt.PointingHandCursor)
        self.setAutoDefault(False)
        self.setAccessibleName(
            " · ".join((item.name, self.sub, self.codes, self.badge))
        )
        hints = (
            [
                f"{i.code} · {i.status} · {i.definition.summary}"
                for i in item.result.issues
            ]
            if item.result
            else []
        )
        self.setToolTip("\n".join(hints) or self.accessibleName())
        self.clicked.connect(lambda: open_record(item.session_id))

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            t = self.window().theme
            p.setRenderHint(G.QPainter.Antialiasing)
            r = self.item
            w, h = self.width(), self.height()
            if self.underMouse() or self.hasFocus() and self.window().keyboard_focus:
                box(
                    p,
                    self.rect(),
                    8,
                    tint(t.sub, 0.07),
                    t.sky if self.hasFocus() else None,
                )
            cy = (h + (9 if self.last and not self.small else 0)) / 2
            left = 0 if self.small else 53
            if left:
                color = t.sky if r.vehicle_id is None else t.sub
                box(p, C.QRectF(0, cy - 19, 39, 39), 11, tint(color, 0.1))
                mark(p, "car", color, 9, cy, 21)
            color = (
                t.hot
                if r.status != "ok"
                else t.amber
                if r.codes
                else t.mint
                if r.result and r.result.clean
                else t.sub
            )
            bw = round(measure(self.badge, 12, True)) + 18
            bx, by = (left, h - 23) if self.small else (w - 53 - bw, cy)
            box(p, C.QRectF(bx, by - 13, bw, 26), 7, tint(color, 0.1))
            text(p, bx + 9, by, self.badge, color, 12, True)
            mark(p, "right", t.sub, w - 37, cy, 17)
            if r.memo:
                mark(p, "edit", t.sub, w - 69 if self.small else bx - 30, cy, 16)
            room = (w - 77 if self.small else bx - 38) - left
            text(p, left, 28, r.name, t.text, 14, True, limit=room)
            text(p, left, 52, self.sub, t.sub, 13, limit=room)
            if self.codes:
                text(
                    p,
                    left,
                    98 if not self.small else 77,
                    self.codes,
                    t.sub,
                    12,
                    limit=room,
                )
            if not self.last:
                p.fillRect(C.QRectF(0, h - 1, w - 10, 1), G.QColor(t.rule))


class History(W.QWidget):
    PAGE_SIZE = 12

    def __init__(self, win, legacy=None):
        super().__init__()
        self.win = win
        self.key = win.in_demo
        self.legacy = legacy
        self.cards = {}
        self.records = []
        self.setObjectName("base")
        self.setAttribute(C.Qt.WA_StyledBackground)
        self.setStyleSheet(
            fields_style(win.theme)
            + """
            QLineEdit#find,QComboBox#filter {min-height:43px;max-height:43px;}
        """
        )
        m = win.metrics
        self.body = column(gap=m.gap)
        self.body.setContentsMargins(m.gutter, 20 if m.compact else 24, m.gutter, 38)
        self.setLayout(self.body)
        heading = column(
            Ink("История", 27, 34, "text", True, -1.1),
            paragraph("Проверки, заметки и сравнение результатов", 13, height=21),
            gap=5,
        )
        actions = row(gap=9)
        if self.key:
            from .exchange import open_session

            actions.addWidget(
                Button(
                    "importSession", "Импорт JSON", "upload", lambda: open_session(win)
                )
            )
        else:
            actions.addWidget(
                Button("legacy", "Старый журнал", "folder", legacy.show_detail)
            )
        actions.addWidget(
            Button(
                "newCheck",
                "Новая проверка",
                "plug",
                win.wizard if self.key else win.connection,
                mode="prime",
            )
        )
        self.body.addLayout(
            column(heading, actions) if m.inner < 685 else row(heading, actions)
        )
        self.placeholder = Ink("Загружаем историю…", 14, 40, "sub")
        self.body.addWidget(self.placeholder)
        self.body.addStretch()
        if self.key:
            self.populate(win.lab.catalog(), "")
        else:
            background(self, history.catalog, self.populate)

    def populate(self, values, error):
        from .history_forms import edit_card

        if error:
            self.placeholder.value = error
            self.placeholder.setAccessibleName(error)
            self.placeholder.setToolTip(error)
            self.placeholder.update()
            return
        self.placeholder.hide()
        self.cards, self.records = values
        # Индекс относится только к текущей загрузке журнала.
        self.pair_index = list(history.comparable(self.records, self.records))
        self.search_index = {r.session_id: history.search_text(r) for r in self.records}
        w = self.win
        m = w.metrics
        panel = Panel(
            m,
            "Проверки",
            name="firstPanel",
        )
        self.count = paragraph("", tone="text")
        self.count.setObjectName("resultCount")
        panel.body.itemAt(0).layout().addWidget(self.count)
        self.body.insertWidget(1, panel)
        self.search = W.QLineEdit()
        self.search.setObjectName("find")
        self.search.setPlaceholderText("Поиск по машине, коду, описанию или заметке")
        self.search.setAccessibleName("Поиск по истории")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(45)
        query, selected = w.history_filter[self.key]
        self.search.setText(query)
        options = {"all": "Все автомобили"}
        options.update(card_options(self.cards))
        options["none"] = "Без привязки"
        self.filter = select(
            "filter",
            options,
            selected if selected in options else "all",
            "Фильтр по машине",
        )
        panel.body.addLayout(
            column(self.search, self.filter, gap=16)
            if m.inner < 640
            else row((self.search, 1), (self.filter, 1), gap=16)
        )
        period, status = w.history_facets.get(self.key, ("all", "all"))
        months = sorted({r.started[:7] for r in self.records if r.time}, reverse=True)
        dates = {"all": "Все даты", **{k: k[5:] + "." + k[:4] for k in months}}
        self.period = select(
            "historyPeriod",
            dates,
            period if period in dates else "all",
            "Месяц проверки",
        )
        self.state = select(
            "historyStatus",
            {
                "all": "Все результаты",
                "codes": "С кодами",
                "clean": "Кодов нет",
                "partial": "Неполное чтение",
                "cancelled": "Отменённые",
                "interrupted": "Прерванные",
                "error": "С ошибкой чтения",
                "monitor": "Записи датчиков",
                "supported": "Списки параметров",
            },
            status,
            "Результат проверки",
        )
        self.compare = Button("compareHistory", "Сравнить", "compare", self.pick_pair)
        panel.body.addSpacing(9)
        panel.body.addLayout(
            (column if m.inner < 630 else row)(self.period, self.state, self.compare)
        )
        self.pair_hint = paragraph("")
        self.pair_hint.setObjectName("pairHint")
        panel.body.addWidget(self.pair_hint)
        self.period.currentIndexChanged.connect(self.refresh)
        self.state.currentIndexChanged.connect(self.refresh)
        panel.body.addSpacing(7)
        self.reset = Button(
            "clearHistoryFilter",
            "Сбросить фильтры",
            "reset",
            self.clear,
            mode="link",
            height=39,
        )
        panel.body.addWidget(self.reset)
        self.pages = select("historyPage", {0: ""}, 0, "Страница истории")
        self.pages.currentIndexChanged.connect(self.render_rows)
        panel.body.addWidget(self.pages)
        self.rows = column(gap=0)
        panel.body.addLayout(self.rows)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        self.refresh(restore=True)
        focus = getattr(w, "history_focus", None)
        if focus is not None:
            w.history_focus = None
            if not any(r.session_id == focus for r in self.results):
                self.clear()
            for index, item in enumerate(self.results):
                if item.session_id == focus:
                    self.pages.setCurrentIndex(index // self.PAGE_SIZE)
                    button = self.findChild(W.QPushButton, "open:" + str(focus))
                    if button:
                        C.QTimer.singleShot(
                            0, button, lambda: button.setFocus(C.Qt.TabFocusReason)
                        )
                    break
        cars = Panel(
            m, "Автомобили", link=("newCard", "Добавить", "add", lambda: edit_card(w))
        )
        self.body.insertWidget(2, cars)
        if not w.in_demo and not w.private:
            from .passport import preview

            cars.body.addWidget(
                Button(
                    "previewVIN",
                    "Проверить VIN без подключения",
                    "car",
                    lambda: preview(w),
                    mode="link",
                )
            )
        if not self.cards:
            cars.body.addWidget(
                paragraph(
                    "Карточек пока нет. Создайте карточку и выберите, какие проверки к ней привязать.",
                    height=35,
                )
            )
        for i, (key, car) in enumerate(self.cards.items()):
            count = sum(r.vehicle_id == key for r in self.records)
            note = (
                f"№ {i + 1 if self.key else key} · "
                + mileage(car.km)
                + f" · Проверок {count}"
            )
            if car.suffix:
                note += " · VIN •••• " + car.suffix
            elif car.legacy:
                note += " · Ручная подпись"
            cars.body.addWidget(
                Entry(
                    m,
                    m.inner - 2 * cars.pad,
                    "manage:" + str(key),
                    car.name,
                    note,
                    "car",
                    "sub",
                    lambda k=key: self.manage(k),
                    divider=bool(i),
                    top=17,
                    bottom=17,
                )
            )
        if self.key:
            self.body.insertLayout(
                3,
                row(
                    Button(
                        "exitHistory",
                        "Выйти из демо",
                        "logout",
                        lambda: w.leave_demo("history"),
                        mode="link",
                    ),
                    None,
                ),
            )
        else:
            self.body.insertLayout(
                3,
                row(
                    Button(
                        "example",
                        "Учебный пример",
                        "flask",
                        self.legacy.example,
                        mode="link",
                    ),
                    Button(
                        "openJSON",
                        "Открыть JSON",
                        "folder",
                        self.legacy.open_record,
                        mode="link",
                    ),
                    None,
                ),
            )

    def manage(self, key):
        from .history_forms import manage

        manage(self.win, self.cards[key], self)

    def refresh(self, *_, restore=False):
        key = self.filter.currentData()
        query = self.search.text()
        self.win.history_filter[self.key] = (query, key)
        results = history.filtered(
            self.records, query, None if key == "none" else key, index=self.search_index
        )
        period, status = self.period.currentData(), self.state.currentData()
        self.win.history_facets[self.key] = (period, status)
        results = [
            r
            for r in results
            if (period == "all" or (r.time and r.started[:7] == period))
            and (
                status == "all"
                or (status == "codes" and r.codes)
                or (
                    status == "clean"
                    and r.status == "ok"
                    and r.result
                    and r.result.clean
                )
                or (
                    status in {"partial", "cancelled", "interrupted", "error"}
                    and r.status == status
                )
                or (status in {"monitor", "supported"} and r.kind == status)
            )
        ]
        self.results = results
        visible_ids = {r.session_id for r in results}
        self.available_pairs = [
            (r, address)
            for r, address in self.pair_index
            if r.session_id in visible_ids
        ]
        self.compare.setEnabled(bool(self.available_pairs))
        self.pair_hint.setVisible(bool(results))
        if self.available_pairs:
            count = len({r.session_id for r, _ in self.available_pairs})
            self.pair_hint.setText(
                f"Записей с подходящей ранней проверкой · {count}. Для сравнения выберите запись и адрес блока."
            )
        elif results:
            self.pair_hint.setText(
                "Для сравнения нужны две проверки одной машины с общим адресом, протоколом, источником и группами кодов."
            )
        self.count.setText(f"{len(results)} из {len(self.records)}")
        self.reset.setVisible(
            bool(query or key != "all" or period != "all" or status != "all")
        )
        with C.QSignalBlocker(self.pages):
            self.pages.clear()
            self.pages.setVisible(len(results) > self.PAGE_SIZE)
            for n in range(0, len(results), self.PAGE_SIZE):
                self.pages.addItem(
                    f"Проверки {n + 1}–{min(n + self.PAGE_SIZE, len(results))} из {len(results)}",
                    n,
                )
            previous = self.win.history_page.get(self.key, 0) if restore else 0
            self.pages.setCurrentIndex(min(previous, self.pages.count() - 1))
        self.render_rows()

    def render_rows(self, *_):
        self.win.history_page[self.key] = max(0, self.pages.currentIndex())
        start = self.pages.currentData() or 0
        results = self.results[start : start + self.PAGE_SIZE]
        signature = tuple(r.session_id for r in results)
        if getattr(self, "visible_ids", None) == signature:
            return
        self.visible_ids = signature
        while self.rows.count():
            node = self.rows.takeAt(0).widget()
            node.hide()
            node.setParent(None)
            node.deleteLater()
        if not results:
            message = (
                "Записей не найдено. Измените запрос или фильтр."
                if self.records
                else "Проверок пока нет. Здесь появятся сохранённые результаты."
            )
            self.rows.addWidget(paragraph(message, 14, height=52))
        else:
            for item in results:
                self.rows.addWidget(
                    HistoryRow(self.win, item, self.open_record, item is results[-1])
                )

    def clear(self):
        self.search.clear()
        self.filter.setCurrentIndex(0)
        self.period.setCurrentIndex(0)
        self.state.setCurrentIndex(0)

    def pick_pair(self):
        from .history_forms import compare

        choices = self.available_pairs
        if not choices:
            self.win.show_sheet(
                "Сравнение",
                "В отобранных проверках нет записи с подходящей ранней парой. Нужны та же машина, источник, протокол, адрес и общие группы ответов.",
            )
            return
        dlg = Dialog(self.win, "Сравнить проверки", wide=True)
        options = {
            i: f"{addr} · {r.display_date} · {r.name}"
            + ("" if self.key else f" · № {r.session_id}")
            for i, (r, addr) in enumerate(choices)
        }
        later = select("after", options, 0, "Поздняя проверка и адрес блока")
        details = paragraph("", tone="text")

        def explain():
            item, address = choices[later.currentData()]
            number = "" if self.key else f" · Проверка № {item.session_id}"
            details.setText(
                f"{item.name} · {item.display_date}\nБлок {address}{number}"
            )
            later.setToolTip(details.text())

        later.currentIndexChanged.connect(explain)
        explain()

        def show():
            r, address = choices[later.currentData()]
            compare(self.win, r, self.records, address)

        dlg.present(
            column(
                paragraph(
                    "Выберите позднюю проверку и блок. Раннюю проверку той же машины можно выбрать из всей совместимой истории."
                ),
                later,
                details,
                dlg.action("comparePair", "К сравнению", "compare", show),
            ),
            365,
        )

    def open_record(self, sid):
        if self.key:
            self.win.open_demo_record(sid)
        else:
            self.legacy.refresh(sid)


def card_options(cards):
    return {
        key: f"{car.name} · № {key if isinstance(key, int) else i}"
        for i, (key, car) in enumerate(cards.items(), 1)
    }
