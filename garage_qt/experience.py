"""Личная история выбранной машины и связанные с ней случаи обслуживания."""

from dataclasses import replace
from PySide6 import QtCore as C, QtWidgets as W
from garage import experience as m, review
from garage.usb import UsbError
from .design import column, row, btn
from .dialogs import Dialog, paragraph, select, frame, open_child, expand
from .widgets import Button
from .history_view import background


def evidence(parent, item):
    dlg = Dialog(parent.win, "Исходная проверка", wide=True)
    layout = column(
        paragraph(f"{item.name} · № {item.session_id} · {item.date}", 15, "text"),
        paragraph("Учебные данные" if item.origin == "demo" else "Личный журнал USB"),
    )
    if item.result:
        for b in item.result.blocks:
            layout.addWidget(paragraph(f"Блок {b.address}", 16, "text"))
            for key, f in b.fields.items():
                text = f.text
                if key == "0101" and hasattr(f.value, "summary"):
                    text = f.value.summary
                layout.addWidget(paragraph(f"{key}    {text}", 14, "text"))
                if f.raw and key in ("03", "07", "0A", "0105", "010C", "010D"):
                    layout.addWidget(paragraph("\n".join(f.raw)))
    else:
        layout.addWidget(paragraph("Ответы отсутствуют."))
    open_child(parent, lambda: dlg.present(layout, 680))


class Personal(Dialog):
    def __init__(self, parent):
        super().__init__(parent.win, "Личная история", wide=True)
        self.item = r = parent.item
        self.rows = (
            parent.original[1] if not parent.key else [*parent.records.values(), r]
        )
        self.jobs = parent.jobs
        self.current = parent.inputs()
        self.cases = []
        self.line = column if self.narrow else row
        demo = r.origin == "demo"
        self.banner = paragraph(
            ("Учебные данные" if demo else "Личный журнал USB")
            + f" · {r.name} · № {r.session_id}\nТолько эта машина. Отклонение от прежних значений само по себе не доказывает неисправность или безопасность поездки."
        )
        self.tab = select(
            "personalTab",
            {"trend": "Привычные значения", "cases": "Случаи и осмотры"},
            "trend",
            "Раздел личной истории",
        )
        addresses = (
            {b.address: "Блок " + b.address for b in r.result.blocks}
            if r.result
            else {}
        )
        addresses = addresses or {"": "Нет адреса блока"}
        self.address = select(
            "personalBlock", addresses, next(iter(addresses)), "Адрес ответа"
        )
        self.trend = paragraph("Получаем историю…", 14, "text")
        self.first = frame(
            column(
                self.address,
                paragraph(
                    "Минимум пять прошлых измерений в одинаковых условиях. Текущая проверка не входит в расчёт."
                ),
                self.trend,
            )
        )
        self.search = W.QLineEdit()
        self.search.setAccessibleName("Поиск по коду, симптому и работе")
        self.search.setPlaceholderText("Код, симптом или работа")
        self.state = select(
            "caseState",
            {
                "all": "Все случаи",
                "full": "С осмотром и повтором",
                "open": "Неполные сведения",
            },
            "all",
            "Полнота сведений",
        )
        self.symptom = select(
            "caseSymptom",
            {"": "Все симптомы", **{k: v[0] for k, v in review.SYMPTOMS.items()}},
            "",
            "Симптом",
        )
        self.pick = select("caseSelection", {0: "Нет записей"}, 0, "Случай")
        self.details = paragraph("", 14, "text")
        self.before = btn(
            "Открыть первую", lambda: evidence(self, self.selected.previous)
        )
        self.after = btn(
            "Открыть проверку", lambda: evidence(self, self.selected.check)
        )
        self.finding = W.QLineEdit()
        self.outcome = W.QLineEdit()
        for field, title in (
            (self.finding, "Что установили при осмотре"),
            (self.outcome, "Что показала повторная проверка"),
        ):
            field.setMaxLength(300)
            field.setPlaceholderText(title)
            field.setAccessibleName(title)
            field.textEdited.connect(self.pending)
        self.save = btn("Сохранить результат осмотра", self.persist, True)
        self.edit = frame(
            column(
                paragraph(
                    "Записывайте только установленные факты. Эти два поля остаются в личной истории и её резервной копии."
                ),
                self.finding,
                self.outcome,
                self.save,
                btn("Отменить правки", self.choose_case),
            )
        )
        self.feedback = paragraph("")
        self.second = frame(
            column(
                paragraph(
                    "Личные записи владельца. Публикаций нет. Совпадение кода не указывает, какую деталь нужно заменить."
                ),
                self.search,
                self.line(self.state, self.symptom),
                self.pick,
                self.details,
                self.line(self.before, self.after),
                self.edit,
                self.feedback,
            )
        )
        self.tab.currentIndexChanged.connect(self.display)
        self.address.currentIndexChanged.connect(self.display)
        self.state.currentIndexChanged.connect(self.filter)
        self.symptom.currentIndexChanged.connect(self.filter)
        self.search.textChanged.connect(self.filter)
        self.pick.currentIndexChanged.connect(self.choose_case)
        self.dirty = False
        self.confirming = False
        self.prompt = paragraph(
            "Сохранить результат осмотра перед закрытием?", 14, "text"
        )
        self.resume = expand(
            Button("resumeNote", "Продолжить ввод", "", self.cancel_close)
        )
        self.discard = expand(
            Button(
                "discardNote", "Не сохранять", "", self.discard_changes, mode="danger"
            )
        )
        self.save_close = expand(
            Button("saveNoteClose", "Сохранить", "", self.save_and_close, mode="prime")
        )
        self.notice = W.QWidget()
        actions = column(
            self.prompt, self.line(self.save_close, self.resume, self.discard)
        )
        actions.setContentsMargins(self.pad, 12, self.pad, 14)
        self.notice.setLayout(actions)
        self.notice.hide()
        self.footer_layout = column(self.notice)
        self.contexts = {}
        self.tab.setEnabled(False)
        self.second.hide()
        self.present(column(self.banner, self.tab, self.first, self.second), 820)
        if demo:
            self.ready((dict(self.win.demo_reviews), {}), "")
        else:
            background(self, lambda: m.load_for(r), self.ready)

    def ready(self, data, error):
        if error:
            self.trend.setText(error)
            return
        self.contexts, self.notes = data
        self.cases = m.cases(self.item, self.rows, self.contexts, self.jobs, self.notes)
        self.tab.setEnabled(True)
        self.filter()
        self.display()

    def display(self):
        trend = self.tab.currentIndex() == 0
        self.first.setVisible(trend)
        self.second.setVisible(not trend)
        if trend:
            lines = m.typical(
                self.item,
                self.current,
                self.rows,
                self.contexts,
                self.address.currentData(),
            )
            self.trend.setText("\n\n".join(lines))

    def filter(self):
        self.pick.blockSignals(True)
        self.pick.clear()
        q = self.search.text().strip().casefold()
        for i, case in enumerate(self.cases):
            key = self.state.currentData()
            if key != "all" and case.complete != (key == "full"):
                continue
            if (
                self.symptom.currentData()
                and case.context.symptom != self.symptom.currentData()
            ):
                continue
            if q in case.details.casefold():
                self.pick.addItem(case.title, i)
        self.pick.blockSignals(False)
        self.choose_case()

    def reject(self):
        if not self.dirty:
            super().reject()
            return
        if self.confirming:
            self.cancel_close()
            return
        self.confirming = True
        self.area.setEnabled(False)
        self.notice.show()
        self.resume.setFocus(C.Qt.FocusReason.TabFocusReason)

    def cancel_close(self):
        self.confirming = False
        self.notice.hide()
        self.area.setEnabled(True)
        self.outcome.setFocus(C.Qt.FocusReason.TabFocusReason)
        self.area.ensureWidgetVisible(self.outcome)

    def discard_changes(self):
        super().reject()

    def save_and_close(self):
        self.cancel_close()
        if self.persist():
            super().accept()
        else:
            self.area.ensureWidgetVisible(self.feedback)

    def pending(self):
        if self.selected and (self.finding.text(), self.outcome.text()) == (
            self.selected.finding,
            self.selected.outcome,
        ):
            self.choose_case()
            return
        self.dirty = True
        self.tab.setEnabled(False)
        for box in (self.search, self.symptom, self.state, self.pick):
            box.setEnabled(False)
        self.feedback.setText("Сохраните или отмените правки перед сменой случая.")

    def choose_case(self):
        self.dirty = False
        self.tab.setEnabled(True)
        for box in (self.search, self.symptom, self.state, self.pick):
            box.setEnabled(True)
        index = self.pick.currentData()
        case = self.selected = self.cases[index] if index is not None else None
        self.pick.setVisible(bool(case))
        self.before.setVisible(bool(case and case.previous))
        self.after.setVisible(bool(case))
        self.edit.setVisible(bool(case and case.job and case.check.origin == "journal"))
        self.details.setText(
            case.details
            if case
            else "Совпадений нет. В разборе сохраните симптом. Для осмотра выберите «После ремонта», более раннюю проверку и работу между датами проверок."
        )
        self.feedback.clear()
        self.finding.setText(case.finding if case else "")
        self.outcome.setText(case.outcome if case else "")

    def persist(self):
        case = self.selected
        try:
            finding, outcome = self.finding.text().strip(), self.outcome.text().strip()
            m.save(case, finding, outcome)
        except UsbError as exc:
            self.feedback.setText(str(exc))
            return
        self.cases[self.pick.currentData()] = replace(
            case, finding=finding, outcome=outcome
        )
        self.filter()
        self.feedback.setText("Результат осмотра сохранён в личном журнале.")
        return True
