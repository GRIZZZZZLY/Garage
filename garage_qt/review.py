"""Цель проверки, ручной выбор условий и разбор в контексте открытой записи."""

from dataclasses import replace
from datetime import datetime
from PySide6 import QtCore as C, QtWidgets as W
from garage import review as m, review_store as store, review_demo, history, brief
from garage.usb import UsbError
from .design import column, row, CheckBox, responsive
from .dialogs import select, paragraph, Dialog, frame
from .widgets import Button, widget
from .section import save_file, session_title


def toolbar(win, sid, study=None, narrow=False):
    goal = select("purpose", m.GOALS, win.review_goal, "Цель диагностики")

    if win.metrics.inner >= 545:
        goal.setMinimumWidth(210)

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
        limit=99999 if narrow else 545,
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


def pair_context(win, before, context):
    """Для новой пары условия раннего сеанса читаем только из него самого."""
    if context.previous == before.session_id:
        return context
    prior = saved(win, before)
    return replace(
        context,
        previous=before.session_id,
        first_phase=prior.phase,
        first_mode=prior.mode,
    )


def saved_review(win, r, records):
    try:
        c = saved(win, r)
        if r.session_id in win.pairs:
            previous, address = win.pairs[r.session_id]
            earlier = next((x for x in records if x.session_id == previous), None)
            if history.compatible(earlier, r, address):
                c = pair_context(win, earlier, c)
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


def show_review(win, sid, goal=None, study=None, *, previous=None):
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
            dlg = ReviewDialog(win, r, records, book, c)
            if goal:
                dlg.goal.setCurrentIndex(dlg.goal.findData(goal))
            if (
                not win.expert
                and win.review_symptom
                and dlg.goal.currentData() == "symptom"
                and not c.recorded
            ):
                dlg.symptom.setCurrentIndex(dlg.symptom.findData(win.review_symptom))
            if previous in dlg.records:
                dlg.prior.setCurrentIndex(dlg.prior.findData(previous))
                dlg.section("compare")
                dlg.first_phase.setFocus()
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
        self.sections = {}
        self.tabs = {}
        self.confirming = False
        titles = {
            "result": "Результат",
            "inputs": "Условия",
            "compare": "Сравнение",
            "details": "Ответы",
            "share": "Отчёт",
        }
        if self.inner < 540:
            self.pages = select("reviewPages", titles, "result", "Раздел разбора")
            self.pages.currentIndexChanged.connect(
                lambda: self.section(self.pages.currentData())
            )
            nav = row(self.pages)
        else:
            nav = row(gap=5)
            for key, title in titles.items():
                tab = Button(
                    "reviewTab:" + key,
                    title,
                    "",
                    lambda k=key: self.section(k),
                    height=36,
                    pad=12,
                )
                tab.setCheckable(True)
                self.tabs[key] = tab
                nav.addWidget(tab)
            nav.addStretch()
        nav.setContentsMargins(self.pad, 8, self.pad, 4)
        self.layout().insertLayout(2, nav)
        self.goal = select("goal", m.GOALS, c.goal, "Цель")
        options = self.line(self.goal)
        body.addLayout(options)
        if item.origin == "demo":
            self.scene = select(
                "reviewScene",
                {"": "Выбранная проверка · демо", **review_demo.EXAMPLES},
                "",
                "Учебный пример",
            )
            options.addWidget(self.scene)
            self.scene.currentIndexChanged.connect(self.example)
        self.top = paragraph("", 16, "text")
        self.top.setObjectName("reviewHeading")
        self.top.setStyleSheet("font-size:16px;font-weight:600")
        self.source = paragraph("")
        self.info = paragraph("", 14, "text")
        self.next_step = paragraph("", 14, "text")
        self.next_step.setStyleSheet(
            f"font-size:14px;font-weight:600;color:{self.theme.sky}"
        )
        self.left = paragraph("", 13, "text")
        self.right = paragraph("", 13, "text")
        self.compare_box = frame(self.line((self.left, 1), (self.right, 1)), pad=12)
        self.help = Button("reviewNext", "", "list", self.jump)
        self.help.setMaximumWidth(self.inner - 22)
        self.help.setMinimumWidth(min(306, self.inner - 20))
        from .log_preview import open_log
        from garage.diagnostic_log import LABEL

        self.share_log = Button(
            "aiLog",
            LABEL,
            "file",
            lambda: open_log(
                win,
                self.item,
                context=self.inputs(),
                doc=self.doc,
                records=[*self.records.values(), *self.linked.values()],
                interval=(self.inputs().left, self.inputs().right) if self.doc else (),
            ),
        )
        self.mode_button = Button(
            "reviewMode", "", "", lambda: win.set_mode(not win.expert), mode="link"
        )
        self.sections["result"] = widget(
            column(
                self.top,
                self.source,
                self.info,
                self.next_step,
                self.help,
                self.share_log,
                self.mode_button,
                gap=11,
            )
        )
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
        self.sections["inputs"] = widget(
            column(
                self.symptom,
                self.question,
                self.detail,
                self.manual,
                paragraph("Условия текущей проверки со слов владельца", 14, "text"),
                self.line(self.phase, self.mode),
                self.work,
                self.trace,
                self.range_box,
                Button(
                    "conditionsResult",
                    "Посмотреть результат",
                    "list",
                    lambda: self.section("result"),
                ),
                gap=10,
            )
        )
        self.sections["compare"] = widget(
            column(
                paragraph("Предыдущая проверка той же машины", 14, "text"),
                self.prior,
                self.pair_fields,
                Button(
                    "currentConditions",
                    "Условия текущей проверки",
                    "edit",
                    lambda: self.section("inputs"),
                ),
                Button(
                    "personalHistory", "Личная история и осмотры", "list", self.personal
                ),
                self.compare_box,
                gap=10,
            )
        )
        self.save = Button(
            "saveContext", "Сохранить условия и связи", "save", self.persist
        )
        self.save.setFixedWidth(121 if self.inner < 510 else 235)
        self.status = paragraph("")
        self.status.setObjectName("saveStatus")
        self.rows = paragraph("", 14, "text")
        self.rows.setObjectName("reviewRows")
        self.rows.setTextInteractionFlags(
            C.Qt.TextSelectableByKeyboard | C.Qt.TextSelectableByMouse
        )
        self.rows.setFocusPolicy(C.Qt.StrongFocus)
        self.sections["details"] = widget(
            column(
                Button("reviewCode", "Справочник кодов", "list", self.lookup), self.rows
            )
        )
        share = column(paragraph("Сводка для передачи", 16, "text"), gap=10)
        self.shop = select(
            "reviewAudience", {0: "Для владельца", 1: "Для сервиса"}, 0, "Получатель"
        )
        share.addWidget(self.shop)
        self.notes = check("Заметки", "reviewNotes")
        self.care = check("Обслуживание", "reviewCare")
        self.cost = check("Расходы", "reviewCost")
        share.addLayout(self.line(self.notes, self.care, self.cost))
        self.preview = paragraph("", 14, "text")
        self.preview.setTextInteractionFlags(
            C.Qt.TextSelectableByMouse | C.Qt.TextSelectableByKeyboard
        )
        self.preview.setObjectName("reviewPreview")

        self.copy = Button(
            "reviewCopy", "Скопировать текст", "file", self.copy_text, mode="prime"
        )
        self.pdf = Button("reviewPdf", "PDF A4", "file", self.export)
        share.addLayout(self.line(self.copy, self.pdf))
        share.addWidget(frame(column(self.preview)))
        share.addWidget(Button("reportLog", LABEL, "file", self.share_log.click))
        self.sections["share"] = widget(share)
        for part in self.sections.values():
            body.addWidget(part)
        body.addStretch()
        self.discard = Button(
            "discardReview",
            "Не сохранять",
            "",
            self.discard_changes,
            mode="danger",
            pad=6,
        )
        self.cancel = Button("cancelClose", "Назад", "", self.cancel_close, pad=6)
        self.discard.hide()
        self.cancel.hide()
        self.footer_layout = column(
            self.status, row(self.save, self.discard, self.cancel, None, gap=5), gap=5
        )
        self.footer_layout.setContentsMargins(self.pad, 7, self.pad, 10)
        self.busy = False
        self.goal.currentIndexChanged.connect(self.change_goal)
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
        self.present(body, 735)
        if c.goal in ("symptom", "repair") and not c.symptom:
            self.section("inputs")

    def section(self, key):
        self.current = key
        for k, page in self.sections.items():
            page.setVisible(k == key)
        for k, b in self.tabs.items():
            b.setChecked(k == key)
            b.mode = "plain" if k == key else "ghost"
            b.update()
        if not self.tabs:
            with C.QSignalBlocker(self.pages):
                self.pages.setCurrentIndex(self.pages.findData(key))
        self.area.verticalScrollBar().setValue(0)

    def change_goal(self):
        if not self.busy:
            self.refresh()
            self.section("result" if self.goal.currentData() == "quick" else "inputs")

    def example(self):
        if self.dirty:
            with C.QSignalBlocker(self.scene):
                self.scene.setCurrentIndex(self.scene.findData(self.key))
            self.status.setText(
                "Сначала сохраните изменения или закройте разбор без сохранения."
            )
            return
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
                **{k: session_title(v) for k, v in self.records.items()},
            },
            c.previous,
        )
        choices(
            self.trace,
            {
                None: "Выберите запись мониторинга вручную"
                if self.linked
                else "Нет связанной записи мониторинга",
                **{k: session_title(v) for k, v in self.linked.items()},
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
        if self.inner < 510:
            self.save.setText("Сохранить")
        self.save.setAccessibleName(self.save.text())
        self.fill_detail(c.detail)
        self.status.setText("")
        self.set_doc(c)
        try:
            self.baseline = self.inputs()
        except ValueError:
            self.baseline = c
        self.busy = False
        self.section("inputs" if key == "sensors" else "result")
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
            "owner"
            if (v(self.phase), v(self.mode)) != (self.context.phase, self.context.mode)
            else self.context.conditions_source,
        )

    def mode_changed(self):
        self.refresh()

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
        self.copy.setAccessibleName(self.copy.text())
        self.dirty = not self.key and self.item.origin in ("demo", "journal")
        try:
            if self.error:
                raise UsbError(self.error)
            c = self.inputs()
            # Без ранее сохранённых условий выбор одной цели служит просмотром.
            preview = (
                not self.context.recorded
                and replace(c, goal=self.baseline.goal) == self.baseline
            )
            self.dirty = self.dirty and c != self.baseline and not preview
            if self.dirty:
                c = replace(c, recorded="")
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
            self.top.setAccessibleName(str(exc))
            self.status.setText(str(exc))
            self.html = ""
            self.next_step.clear()
            self.source.clear()
            self.info.clear()
            self.rows.clear()
            self.preview.clear()
            self.compare_box.hide()
            self.set_valid(False)
            return
        self.set_valid(True)
        if not self.confirming:
            self.status.setText(
                "Есть несохранённые изменения"
                if self.dirty
                else "Предпросмотр · запись не изменяется"
                if self.key
                or self.item.origin == "file"
                or (preview and c != self.baseline)
                else "Условия сохранены. Исходные ответы не менялись."
                if self.context.recorded
                else "Изменений нет"
            )
        self.out = out
        heading, issues = (
            brief.owner_summary(item.result, out) if item.result else (out.heading, [])
        )
        self.top.setText(heading)
        self.top.setAccessibleName(heading)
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
                    *issues,
                    *(
                        fact
                        for fact in out.facts
                        if not issues or not fact.startswith("Получены коды · ")
                    ),
                    *out.limits,
                    *out.changes,
                    *(["Напоминания", *out.reminders] if out.reminders else []),
                    out.reason,
                ]
                if x and x != out.heading
            )
        )
        self.mode_button.setText(
            "Обычный режим" if self.win.expert else "Экспертный режим"
        )
        self.mode_button.setAccessibleName(self.mode_button.text())
        if not self.win.expert:
            from .owner import owner_result

            heading, rows = owner_result(item, out)
            self.top.setText(heading)
            self.top.setAccessibleName(heading)
            self.info.setText("\n".join(rows))
        self.next_step.setText(out.step)
        self.help.setText(
            out.action if out.reason or out.gaps else "Показать исходные ответы"
        )
        self.help.setAccessibleName(self.help.text())
        self.rows.setText(
            "\n".join(
                [
                    out.current,
                    "Что не удалось проверить",
                    *(out.gaps or ["Нет пропусков в запрошенных группах"]),
                    *out.reference,
                    "Для сервиса",
                    brief.code_details(item),
                    *out.technical,
                ]
            )
        )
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
        text = out.text(shop, extra=extra)
        if issues and not shop:
            lines = [
                line
                for line in text.splitlines()[1:]
                if not line.startswith("Получены коды · ")
            ]
            text = "\n".join([heading, *issues, *lines])
        self.preview.setText(text)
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
        self.share_log.setEnabled(value)
        for button in (self.save, self.copy, self.pdf, self.help):
            button.setEnabled(value)

    def jump(self):
        compare = self.out.reason and not self.out.gaps
        self.section("compare" if compare else "details")
        (self.prior if compare else self.rows).setFocus(C.Qt.TabFocusReason)

    def reject(self):
        if not self.dirty:
            return super().reject()
        if self.confirming:
            self.cancel_close()
            return
        self.confirming = True
        self.status.setText(
            "Сохранить изменения перед закрытием?"
            if self.save.isEnabled()
            else "Сохранение недоступно. Закрыть без сохранения?"
        )
        self.area.setEnabled(False)
        self.discard.show()
        self.cancel.show()
        self.cancel.setFocus(C.Qt.TabFocusReason)

    def discard_changes(self):
        super().reject()

    def cancel_close(self):
        self.confirming = False
        self.discard.hide()
        self.cancel.hide()
        self.area.setEnabled(True)
        self.refresh()
        self.x_button.setFocus(C.Qt.TabFocusReason)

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
        pair = self.win.pairs.get(self.item.session_id)
        if pair and pair[0] != c.previous:
            self.win.pairs.pop(self.item.session_id)
        self.context = c
        self.original = (self.item, self.original[1], c)
        self.baseline = c
        self.refresh()
        if self.confirming:
            self.accept()

    def plot(self):
        from .telemetry import view

        self.child_view(lambda: view(self.win, self.doc, self.caption))

    def lookup(self):
        from .codebook import Codebook

        self.child_view(lambda: Codebook(self.win, self.item.result))

    def personal(self):
        from .experience import Personal

        self.child_view(lambda: Personal(self))

    def child_view(self, open_child_fn):
        from .dialogs import open_child

        open_child(self, open_child_fn)

    def copy_text(self):
        W.QApplication.clipboard().setText(self.preview.text())
        self.copy.setText("Скопировано")
        self.copy.setAccessibleName(self.copy.text())

    def export(self):
        from .reports import to_pdf

        save_file(self.win, "Garage Lab.pdf", lambda path: to_pdf(path, self.html))
