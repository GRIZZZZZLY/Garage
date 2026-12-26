"""Общие элементы диагностики и карточки кода."""

from garage.codes import catalog
from PySide6 import QtCore as C, QtWidgets as W
from garage.obd import FROZEN, LIVE
from .design import column, label, row
from .dialogs import Dialog, notice, paragraph, separator
from .overview_data import METRICS
from .widgets import Ink, Button


def table(
    theme, headings, rows, ratios, *, narrow=False, technical=False, compare=False
):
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
            if compare and i and j:
                cell.setAlignment(C.Qt.AlignRight | C.Qt.AlignVCenter)
                if j == 2 and values[1] != value:
                    style += f"font-weight:600;color:{theme.sky};"
                    cell.setAccessibleName(
                        f"После · {value} · отличается от первой записи"
                    )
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
    entry = a.definition
    body = column(gap=0)
    badge = label(("Метка " if study.origin == "trip" else "Блок ") + a.address)
    tone = t.sky if a.request == "07" else t.amber
    badge.setStyleSheet(
        f"font-size:12px;font-weight:700;padding:5px 9px;border-radius:6px;color:{tone};background:{t.soft};"
    )
    from garage.conclusion import description, MEANING

    title = paragraph(description(a), 17, "text", 26)
    title.setStyleSheet("font-size:17px;font-weight:700;")
    body.addLayout(column(title, badge) if dlg.narrow else row((title, 1), badge))
    body.addSpacing(10)
    body.addWidget(
        paragraph("Обнаружено в этой проверке · " + study.caption, 13, "text")
    )
    body.addWidget(paragraph(MEANING[a.request], 14, "text"))
    if entry.detail and entry.kind != "unknown":
        body.addWidget(paragraph(entry.detail, 14, height=23))
    if catalog().warning:
        body.addWidget(paragraph(catalog().warning))
    if a.reference:
        body.addSpacing(6)
        body.addWidget(paragraph("Текущая справка · " + a.reference, 12))
    if study.origin == "journal":
        body.addSpacing(4)
        body.addWidget(paragraph(a.provenance, 12))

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
    section("Что проверить" if entry.advice else "Как уточнить значение")
    body.addWidget(paragraph(entry.checks, 14, height=46 if a.freeze else 23))
    section("Что обсудить с мастером")
    body.addWidget(paragraph(entry.question, 14, height=46))
    section("История кода")
    if study.origin == "journal" and "vehicle_id" not in study.record.keys():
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
    from .log_preview import open_log
    from garage.diagnostic_log import LABEL

    body.addWidget(
        Button("aiLog", LABEL, "file", lambda: open_log(win, study=study, focus=a.code))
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
    )
    height = 850 if a.freeze else 678
    dlg.present(body, height)
    if dlg.height() < height:
        # Полоса прокрутки занимает часть правого поля, ширина таблицы сохраняется.
        body.setContentsMargins(dlg.pad, dlg.pad, dlg.pad - 10, dlg.pad)
