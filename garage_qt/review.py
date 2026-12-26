"""Цель проверки, ручной выбор условий и разбор в контексте открытой записи."""

from dataclasses import replace
from datetime import datetime
from PySide6 import QtCore as C, QtWidgets as W
from garage import review as m, review_store as store, review_demo, history, brief
from garage.usb import UsbError
from .design import column, row, CheckBox, responsive
from .dialogs import select, paragraph, Dialog, separator, frame
from .widgets import Button
from .section import save_file


def toolbar(win, sid, study=None):
    goal = select("purpose", m.GOALS, win.review_goal, "Цель диагностики")

    def selected():
        win.review_goal = goal.currentData()
        goal.setProperty("explicit", True)

    goal.currentIndexChanged.connect(selected)
    if sid is None and not study:
        return column(
            goal,
            paragraph(
                "Откройте запись из истории или файла, начните проверку или попробуйте демо. Выбор цели не запускает обмен."
            ),
        )
    return responsive(
        win,
        goal,
        Button(
            "analyse",
            "Разобрать эту проверку",
            "list",
            lambda: show_review(
                win,
                sid,
                goal.currentData()
                if goal.property("explicit") or goal.currentData() != "quick"
                else None,
                study,
            ),
        ),
        None,
        limit=545,
    )


def saved(win, r):
    return (
        win.demo_reviews.get(r.session_id, m.Context())
        if r.origin == "demo"
        else store.load(r)
    )


def related(r, records, c):
    return next(
        (a for a in records if a.session_id == c.previous and m.eligible(a, r)), None
    )


def saved_review(win, r, records):
    try:
        c = saved(win, r)
        other = next(
            (x for x in records if x.session_id == c.trace and store.associated(r, x)),
            None,
        )
        doc = store.trace(other) if other else None
        return m.analyse(
            r, c, related(r, records, c), doc, other.display_date if other else ""
        ), c
    except UsbError as exc:
        out = m.analyse(r)
        out.limits.append(str(exc))
        return out, m.Context()


def show_review(win, sid, goal=None, study=None):
    from .workspace import load_owner
    from .history_view import background

    if win.sheet:
        return
    page = win.active

    def ready(data, error):
        if win.sheet or page is not win.active:
            return
        if error:
            win.notify(error)
            return
        cards, records, book = data
        r = next((x for x in records if x.session_id == sid), None)
        if not r:
            win.notify("Откройте проверку заново в истории.")
            return
        try:
            c = saved(win, r)
            if goal:
                c = replace(c, goal=goal)
            ReviewDialog(win, r, records, book, c)
        except UsbError as exc:
            win.notify(str(exc))

    if study and study.origin in ("trip", "file"):
        r = history.Check(
            "file",
            None,
            study.caption,
            "",
            study.result.source,
            "file",
            "",
            study.result.status,
            None,
            "",
            study.result.protocol,
            study.result,
            origin="file",
        )
        ReviewDialog(win, r, [], None, m.Context(goal or "quick"))
    elif win.in_demo:
        ready((*win.lab.catalog(), win.lab.book), "")
    else:
        background(page, load_owner, ready)


def choices(box, options, value):
    box.blockSignals(True)
    box.clear()
    for k, v in options.items():
        box.addItem(v, k)
    box.setCurrentIndex(list(options).index(value) if value in options else 0)
    box.blockSignals(False)


def check(title, key):
    box = CheckBox(title)
    box.setObjectName(key)
    return box


class ReviewDialog(Dialog):
    def __init__(self, win, item, records, book, c):
        super().__init__(
            win,
            "Разбор проверки" + (" · Учебные данные" if item.origin == "demo" else ""),
            wide=True,
        )
        self.book = book
        self.original = (item, records, c)
        self.docs = {}
        self.line = column if self.inner < 510 else row
        body = column(gap=11)
        self.goal = select("goal", m.GOALS, c.goal, "Цель")
        body.addWidget(self.goal)
        if item.origin == "demo":
            self.scene = select(
                "reviewScene",
                {"": "Выбранная проверка · демо", **review_demo.EXAMPLES},
                "",
                "Учебный пример",
            )
            body.addWidget(self.scene)
            self.scene.currentIndexChanged.connect(self.example)
        self.top = paragraph("", 16, "text")
        self.top.setObjectName("reviewHeading")
        self.top.setStyleSheet("font-size:16px;font-weight:600")
        self.source = paragraph("")
        self.info = paragraph("", 14, "text")
        self.left = paragraph("", 13, "text")
        self.right = paragraph("", 13, "text")
        self.compare_box = frame(self.line((self.left, 1), (self.right, 1)), pad=12)
        self.help = Button("reviewNext", "", "list", self.jump)
        self.help.setMaximumWidth(self.inner - 22)
        body.addWidget(self.top)
        body.addWidget(self.source)
        body.addWidget(self.compare_box)
        body.addWidget(self.info)
        body.addWidget(self.help)
        self.symptom = select(
            "symptom",
            {"": "Без жалобы", **{k: v[0] for k, v in m.SYMPTOMS.items()}},
            "",
            "Симптом",
        )
        self.question = paragraph("")
        self.detail = select("detail", {"Не знаю": "Не знаю"}, "Не знаю", "Уточнение")
        self.manual = check("Выполнен внешний осмотр · отмечено владельцем", "manual")
        self.phase = select("phase", m.PHASE, "", "Прогрев")
        self.mode = select("mode", m.MODE, "", "Режим двигателя")
        self.prior = select(
            "previous", {None: "Без сравнения"}, None, "Более ранняя запись"
        )
        self.first_phase = select("firstPhase", m.PHASE, "", "Прогрев раньше")
        self.first_mode = select("firstMode", m.MODE, "", "Режим раньше")
        self.pair_fields = frame(self.line(self.first_phase, self.first_mode), pad=3)
        self.work = select(
            "work", {None: "Без события обслуживания"}, None, "Событие обслуживания"
        )
        self.trace = select(
            "linkedTrace",
            {None: "Без записи мониторинга"},
            None,
            "Мониторинг той же машины",
        )
        self.mark = select(
            "eventMark",
            {None: "Без отметки"},
            None,
            "Отметка события со слов владельца",
        )
        self.bounds = []
        for title in ("От", "До"):
            box = W.QDoubleSpinBox()
            box.setAccessibleName(title + " начала записи, с")
            box.setPrefix(title + " ")
            box.setSuffix(" с")
            box.setRange(0, 610)
            box.setDecimals(3)
            box.setMinimumHeight(38)
            self.bounds.append(box)
        self.graph = Button("reviewGraph", "График записи", "chart", self.plot)
        self.range_box = frame(
            column(self.mark, self.line(*self.bounds, self.graph)), pad=5
        )
        body.addWidget(separator())
        body.addWidget(self.symptom)
        body.addWidget(self.question)
        body.addWidget(self.detail)
        body.addWidget(self.manual)
        body.addWidget(
            paragraph("Условия текущей проверки со слов владельца", 14, "text")
        )
        body.addLayout(self.line(self.phase, self.mode))
        body.addWidget(self.trace)
        body.addWidget(self.range_box)
        body.addWidget(paragraph("Сравнение с предыдущей проверкой", 14, "text"))
        body.addWidget(self.prior)
        body.addWidget(self.pair_fields)
        body.addWidget(self.work)
        self.save = Button(
            "saveContext", "Сохранить условия и связи", "save", self.persist
        )
        body.addWidget(self.save)
        self.status = paragraph("")
        body.addWidget(self.status)
        body.addWidget(separator())
        self.rows = paragraph("", 14, "text")
        self.rows.setObjectName("reviewRows")
        body.addWidget(self.rows)
        body.addWidget(Button("reviewCode", "Справочник кодов", "list", self.lookup))
        body.addWidget(paragraph("Сводка для передачи", 16, "text"))
        self.shop = select(
            "reviewAudience", {0: "Для владельца", 1: "Для сервиса"}, 0, "Получатель"
        )
        body.addWidget(self.shop)
        self.notes = check("Заметки", "reviewNotes")
        self.care = check("Обслуживание", "reviewCare")
        self.cost = check("Расходы", "reviewCost")
        body.addLayout(self.line(self.notes, self.care, self.cost))
        self.preview = paragraph("", 13, "text")
        self.preview.setTextInteractionFlags(C.Qt.TextSelectableByMouse)
        self.preview.setObjectName("reviewPreview")
        body.addWidget(frame(column(self.preview)))
        self.copy = Button(
            "reviewCopy", "Скопировать текст", "file", self.copy_text, mode="prime"
        )
        self.pdf = Button("reviewPdf", "PDF A4", "file", self.export)
        body.addLayout(self.line(self.copy, self.pdf))
        self.busy = False
        self.goal.currentIndexChanged.connect(self.refresh)
        self.symptom.currentIndexChanged.connect(self.ask)
        self.prior.currentIndexChanged.connect(self.choose_previous)
        self.trace.currentIndexChanged.connect(self.choose_trace)
        for ctrl in (
            self.detail,
            self.mode,
            self.phase,
            self.first_phase,
            self.first_mode,
            self.work,
            self.mark,
            self.shop,
        ):
            ctrl.currentIndexChanged.connect(self.refresh)
        for field in (self.manual, self.notes, self.care, self.cost):
            field.toggled.connect(self.refresh)
        for box in self.bounds:
            box.valueChanged.connect(self.refresh)
        self.load(item, records, c)
        self.present(body, 890)

    def example(self):
        key = self.scene.currentData()
        if key:
            item, first, c = review_demo.example(key)
            self.load(item, [first] if first else [], c, key)
        else:
            self.load(*self.original)
        self.area.verticalScrollBar().setValue(0)

    def load(self, r, records, c, key=""):
        self.busy = True
        self.key = key
        self.item = r
        self.context = c
        self.doc = None
        self.records = {a.session_id: a for a in records if m.eligible(a, r)}
        self.linked = {a.session_id: a for a in records if store.associated(r, a)}
        self.jobs = (
            self.book.entries(r.vehicle_id)
            if self.book and r.vehicle_id and not key
            else {}
        )
        for ctrl, val in (
            (self.goal, c.goal),
            (self.phase, c.phase),
            (self.mode, c.mode),
            (self.symptom, c.symptom),
            (self.first_phase, c.first_phase),
            (self.first_mode, c.first_mode),
        ):
            ctrl.setCurrentIndex(ctrl.findData(val))
        self.manual.setChecked(c.manual)
        for box in (self.notes, self.care, self.cost):
            box.setChecked(False)
        choices(
            self.work,
            {
                None: "Без события обслуживания",
                **{k: j.day + " · " + j.name for k, j in self.jobs.items()},
            },
            c.event if m.event_stamp(self.jobs.get(c.event)) == c.event_stamp else None,
        )
        choices(
            self.prior,
            {
                None: "Выберите более раннюю проверку"
                if self.records
                else "Нет более ранней проверки этой машины",
                **{
                    k: v.display_date + " · " + v.summary
                    for k, v in self.records.items()
                },
            },
            c.previous,
        )
        choices(
            self.trace,
            {
                None: "Выберите запись мониторинга вручную"
                if self.linked
                else "Нет связанной записи мониторинга",
                **{k: "Мониторинг · " + v.display_date for k, v in self.linked.items()},
            },
            r.session_id if r.kind == "monitor" else c.trace,
        )
        self.trace.setEnabled(r.kind != "monitor")
        self.save.setVisible(not key and r.origin in ("demo", "journal"))
        self.save.setText(
            "Сохранить в демо до сброса"
            if r.origin == "demo"
            else "Сохранить условия и связи"
        )
        self.fill_detail(c.detail)
        self.status.setText("")
        self.set_doc(c)
        self.busy = False
        self.refresh()

    def fill_detail(self, value):
        spec = m.SYMPTOMS.get(self.symptom.currentData(), ("", ""))
        self.question.setText(spec[1])
        choices(self.detail, {x: x for x in ("Не знаю", *spec[2:])}, value)

    def ask(self):
        if not self.busy:
            self.fill_detail("Не знаю")
            self.refresh()

    def choose_previous(self):
        if self.busy:
            return
        other = self.records.get(self.prior.currentData())
        try:
            prev = saved(self.win, other) if other and not self.key else m.Context()
        except UsbError:
            prev = m.Context()
        self.first_phase.setCurrentIndex(self.first_phase.findData(prev.phase))
        self.first_mode.setCurrentIndex(self.first_mode.findData(prev.mode))
        self.refresh()

    def choose_trace(self):
        if not self.busy:
            self.busy = True
            self.set_doc(m.Context())
            self.busy = False
            self.refresh()

    def set_doc(self, c):
        other = self.linked.get(self.trace.currentData())
        self.error = ""
        self.doc = None
        self.caption = ""
        if self.key == "sensors":
            self.doc = review_demo.recording()
            self.caption = "учебная запись"
        elif other:
            try:
                if other.session_id not in self.docs:
                    self.docs[other.session_id] = store.trace(other)
                self.doc = self.docs[other.session_id]
                self.caption = other.display_date + " · USB"
            except UsbError as exc:
                self.error = str(exc)
        marks = self.doc["marks"] if self.doc else []
        choices(
            self.mark,
            {
                None: "Без отметки события",
                **{v: f"Отметка владельца · {v:g} с" for v in marks},
            },
            c.mark,
        )
        end = max([self.doc["points"][-1]["t"], *marks]) if self.doc else 610
        for box, value in zip(self.bounds, (c.left, c.right)):
            box.setMaximum(round(end + 0.0005, 3))
            box.setValue(value)

    def inputs(self):
        def v(box):
            return box.currentData()

        goal = v(self.goal)
        sym = v(self.symptom) if goal in ("symptom", "repair") else ""
        return m.Context(
            goal,
            v(self.phase),
            v(self.mode),
            sym,
            v(self.detail) if sym else "Не знаю",
            v(self.prior),
            v(self.first_phase),
            v(self.first_mode),
            v(self.work) if goal == "repair" else None,
            self.manual.isChecked() and goal in ("trip", "winter"),
            v(self.trace),
            v(self.mark),
            *(b.value() for b in self.bounds),
            self.context.recorded,
            m.event_stamp(self.jobs.get(v(self.work))) if goal == "repair" else "",
        )

    def refresh(self):
        if self.busy:
            return
        goal = self.goal.currentData()
        complaint = goal in ("repair", "symptom")
        self.symptom.setVisible(complaint)
        self.question.setVisible(complaint and bool(self.symptom.currentData()))
        self.detail.setVisible(not self.question.isHidden())
        self.manual.setVisible(goal in ("trip", "winter"))
        self.pair_fields.setVisible(self.prior.currentData() is not None)
        self.work.setVisible(goal == "repair")
        self.trace.setVisible(self.key != "sensors")
        self.range_box.setVisible(bool(self.doc))
        self.copy.setText("Скопировать текст")
        try:
            if self.error:
                raise UsbError(self.error)
            c = self.inputs()
            item = (
                store.monitor(self.item, self.doc)
                if self.item.kind == "monitor" and self.doc
                else self.item
            )
            reminders = [
                j.name + " · " + j.remaining(item.km, self.book.today)[0]
                for j in self.jobs.values()
                if not j.closed and (j.next_day or j.due)
            ]
            out = m.analyse(
                item, c, self.records.get(c.previous), self.doc, self.caption, reminders
            )
        except (ValueError, UsbError) as exc:
            self.top.setText(str(exc))
            self.source.clear()
            self.info.clear()
            self.rows.clear()
            self.preview.clear()
            self.compare_box.hide()
            self.set_valid(False)
            return
        self.set_valid(True)
        self.out = out
        self.top.setText(out.heading)
        self.top.setAccessibleName(out.heading)
        self.top.setStyleSheet(
            "font-size:16px;font-weight:600;color:"
            + str(self.theme.hot if out.gaps else self.theme.text)
        )
        self.source.setText(out.source + " · " + out.owner)
        self.compare_box.setVisible(bool(out.previous))
        self.left.setText(out.previous)
        self.right.setText(out.current)
        self.info.setText(
            "\n".join(
                x
                for x in [
                    *out.gaps[1:],
                    *out.facts,
                    *out.limits,
                    *out.changes,
                    *(["Напоминания", *out.reminders] if out.reminders else []),
                    out.reason,
                    out.step,
                ]
                if x and x != out.heading
            )
        )
        self.help.setText(
            out.action if out.reason or out.gaps else "Показать исходные ответы"
        )
        self.rows.setText("\n".join([out.current, *out.reference, *out.technical]))
        event = self.jobs.get(c.event)
        works = [event] if event else []
        extra = []
        if self.notes.isChecked() and item.memo:
            extra.append("Заметка · " + item.memo)
        if event and self.care.isChecked():
            extra.append(event.day + " · " + event.name)
            if self.notes.isChecked():
                extra.append(event.note)
        if event and self.cost.isChecked():
            extra.append("Расходы · " + event.cost)
        self.cost.setEnabled(bool(event))
        self.care.setEnabled(bool(event))
        shop = bool(self.shop.currentData())
        self.preview.setText(out.text(shop, extra=extra))
        self.html = brief.report(
            item,
            shop,
            self.notes.isChecked(),
            works if self.care.isChecked() else (),
            analysis=out,
            expenses=self.cost.isChecked(),
            costs=works if self.cost.isChecked() and not self.care.isChecked() else (),
        )

    def set_valid(self, value):
        for button in (self.save, self.copy, self.pdf, self.help):
            button.setEnabled(value)

    def jump(self):
        target = self.prior if self.out.reason and not self.out.gaps else self.rows
        self.area.ensureWidgetVisible(target, 0, 20)
        target.setFocus()

    def persist(self):
        c = replace(self.inputs(), recorded=datetime.now().strftime("%d.%m.%Y %H:%M"))
        try:
            if self.item.origin == "demo":
                self.win.demo_reviews[self.item.session_id] = c
            else:
                store.save(self.item, c)
        except UsbError as exc:
            self.status.setText(str(exc))
            return
        self.context = c
        self.original = (self.item, self.original[1], c)
        self.status.setText("Условия сохранены. Исходные ответы не менялись.")
        self.refresh()

    def plot(self):
        from .telemetry import view

        self.child_view(lambda: view(self.win, self.doc, self.caption))

    def lookup(self):
        from .codebook import Codebook

        self.child_view(lambda: Codebook(self.win, self.item.result))

    def child_view(self, open_child):
        old = self.focusWidget()
        self.hide()
        self.shade.hide()
        self.win.sheet = None
        open_child()

        def restore():
            self.win.sheet = self
            self.shade.show()
            self.shade.raise_()
            self.show()
            self.raise_()
            if old:
                old.setFocus()

        self.win.sheet.finished.connect(restore)

    def copy_text(self):
        W.QApplication.clipboard().setText(self.preview.text())
        self.copy.setText("Скопировано")

    def export(self):
        from .reports import to_pdf

        save_file(self.win, "Garage.pdf", lambda path: to_pdf(path, self.html))
