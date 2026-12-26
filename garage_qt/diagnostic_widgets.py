"""Общие элементы диагностики и карточки кода."""

from PySide6 import QtCore as C, QtWidgets as W
from garage.obd import FROZEN, LIVE
from .design import column, label, row
from .dialogs import Dialog, notice, paragraph, separator
from .overview_data import METRICS
from .widgets import Ink


def table(theme, headings, rows, ratios, *, narrow=False, technical=False):
    """Текст доступен для копирования. На узком экране у каждой ячейки своя подпись."""
    layout = column(gap=0)
    for i, values in enumerate((headings, *rows)):
        if narrow and not i:
            continue
        line = column(gap=4) if narrow else row(gap=0)
        if narrow:
            line.setContentsMargins(0, 10, 0, 10)
        for j, value in enumerate(values):
            cell = label(value, "", True)
            cell.setTextFormat(C.Qt.PlainText)
            cell.setTextInteractionFlags(
                C.Qt.TextSelectableByMouse | C.Qt.TextSelectableByKeyboard
            )
            if technical and i:
                cell.setFocusPolicy(C.Qt.StrongFocus)
                cell.setAccessibleName(f"{headings[j]} · {value}")
            cell.setMinimumWidth(0)
            cell.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
            size = 12 if not i or technical else 13
            style = f"font-size:{size}px;"
            if technical:
                style += "font-family:Consolas;"
            if not i:
                style += f"font-weight:600;background:{theme.soft};color:{theme.sub};"
            if narrow:
                if j:
                    line.addWidget(Ink(headings[j], 12, 19, "sub"))
                else:
                    style += "font-weight:700;"
                line.addWidget(cell)
            else:
                cell.setContentsMargins(12, 8, 12, 8)
                cell.setMinimumHeight(44 if not i else 45 + int(i % 2 == 0))
                line.addWidget(cell, ratios[j])
            cell.setStyleSheet(style)
        layout.addLayout(line)
        if i < len(rows):
            layout.addWidget(separator())
    return layout


def freeze_table(theme, block, narrow, heading="При проверке"):
    rows = [
        (METRICS[i][0], block.get(f).text, block.get(q).text)
        for i, (q, f) in enumerate(zip(LIVE, FROZEN, strict=True))
    ]
    return table(
        theme, ("Параметр", "При ошибке", heading), rows, (38, 31, 31), narrow=narrow
    )


MESSAGES = {
    "P0301": (
        "Блок зарегистрировал пропуски воспламенения в первом цилиндре.",
        "Стоит проверить зажигание, подачу топлива и герметичность цилиндра. Один код не указывает, какую деталь менять.",
        "При каких оборотах и температуре возникала вибрация? Как проверить, что пропуски повторяются именно в первом цилиндре?",
    ),
    "P0133": (
        "Сигнал первого кислородного датчика в ряду 1 менялся медленнее ожидаемого.",
        "Стоит проверить проводку, состав смеси и герметичность выпуска.",
        "Как меняется сигнал при прогреве двигателя? Есть ли другие коды, связанные с составом смеси?",
    ),
}


class FrameDetails(W.QWidget):
    """Таблица или сообщение с кратким представлением для экранного диктора."""

    def __init__(self, summary, contents):
        super().__init__()
        self.setAccessibleName("Стоп-кадр № 0")
        self.setAccessibleDescription(summary)
        self.setLayout(contents)

    def text(self):
        return self.accessibleDescription()


class HistoryResult(C.QObject):
    ready = C.Signal(str)


class PreviousChecks(C.QRunnable):
    """Декодирование копий строк журнала без блокировки окна и обращения к БД."""

    def __init__(self, study, issue):
        super().__init__()
        self.study, self.issue = study, issue
        self.result = HistoryResult()

    def run(self):
        lines = list(self.study.earlier(None, self.issue))
        self.result.ready.emit(
            "\n".join(lines) or "В доступных предыдущих проверках совпадений нет."
        )


def issue_dialog(win, study, a):
    block = study.result.at(a.address)
    dlg = Dialog(win, a.code + " · " + a.group, wide=True)
    t = win.theme
    explanation, causes, question = MESSAGES.get(
        a.code,
        (
            "В Garage пока нет проверенного описания этого кода.",
            "Сверьте код с документацией производителя для конкретного блока и версии ПО.",
            "Какой блок передал код? Как уточнить условия его регистрации и проверить причину?",
        ),
    )
    body = column(gap=0)
    badge = label(("Метка " if study.origin == "trip" else "Блок ") + a.address)
    tone = t.sky if a.request == "07" else t.amber
    badge.setStyleSheet(
        f"font-size:12px;font-weight:700;padding:5px 9px;border-radius:6px;color:{tone};background:{t.soft};"
    )
    title = paragraph(a.title, 17, "text", 26)
    title.setStyleSheet("font-size:17px;font-weight:700;")
    body.addLayout(column(title, badge) if dlg.narrow else row((title, 1), badge))
    body.addSpacing(6 if a.freeze else 5)
    body.addWidget(paragraph(explanation, 14, height=23))

    def section(name):
        body.addSpacing(16)
        body.addWidget(Ink(name, 15, 23, "text", True, -0.25))
        body.addSpacing(7)

    if a.freeze:
        section("Стоп-кадр № 0")
        body.addSpacing(9)
        summary = "Стоп-кадр № 0 · " + a.freeze
        contents = freeze_table(t, block, dlg.narrow, "При опросе")
    else:
        if study.result.status == "error" and block.cause.status == "skipped":
            summary = "Связь прервалась до чтения стоп-кадра."
        elif block.cause.status == "ok":
            summary = f"Стоп-кадр относится к сохранённому коду {block.cause.text}. Для этой записи условий нет."
        else:
            summary = "Стоп-кадр № 0 · " + block.cause.text
        body.addSpacing(16)
        contents = column(notice(t, summary, "sub", "info", 51))
    dlg.body = FrameDetails(summary, contents)
    body.addWidget(dlg.body)
    section("Возможные причины" if a.code in MESSAGES else "Как уточнить значение")
    body.addWidget(paragraph(causes, 14, height=46 if a.freeze else 23))
    section("Что обсудить с мастером")
    body.addWidget(paragraph(question, 14, height=46))
    section("История кода")
    if study.origin == "journal":
        body.addWidget(
            paragraph(
                "Для старого журнала профиль выбран вручную. После переноса учитывается привязка к конкретной карточке."
            )
        )
    body.addWidget(paragraph("●    " + study.caption + " · " + a.group, 13, "text", 35))
    if study.origin == "journal":
        history = paragraph("Проверяем предыдущие записи…", 13, "text", 35)
        body.addWidget(history)
        job = PreviousChecks(study, a)
        # При закрытии Qt сам отсоединяет уничтоженный QLabel.
        job.result.ready.connect(history.setText, C.Qt.QueuedConnection)
        C.QThreadPool.globalInstance().start(job)
    else:
        for value in study.earlier(win, a):
            body.addWidget(paragraph("●    " + value, 13, "text", 35))
    if study.origin in ("file", "trip") or (win.demo and not win.demo.linked):
        body.addWidget(paragraph("Сопоставимая история недоступна."))
    question_button = None
    if study.origin in ("demo", "journal"):

        def ask():
            win.pending_question = a.code
            win.extra("assistant", sid=study.session)

        question_button = dlg.action(
            "ask:" + a.code, "Спросить о " + a.code, "spark", ask, full=False
        )
    dlg.footer(
        body,
        "diag",
        "Все результаты",
        "diag",
        lambda: win.diagnose(study, "codes", a.address),
        180,
        back=lambda: win.diagnose(study, "log", a.address),
        cancel="Журнал блока",
        extra=question_button,
    )
    dlg.present(body, 795 if a.freeze else 559)
    if dlg.height() < (795 if a.freeze else 559):
        # Полоса прокрутки занимает часть правого поля, ширина таблицы сохраняется.
        body.setContentsMargins(dlg.pad, dlg.pad, dlg.pad - 10, dlg.pad)
