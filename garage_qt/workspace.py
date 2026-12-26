"""Явный выбор между данными лаборатории, локальным журналом и учебной библиотекой."""

from PySide6 import QtWidgets as W, QtCore as C
from garage import history
from garage.service import Book
from .dialogs import paragraph, select
from .section import page, session_title, panel
from .design import column
from .shell import PAGES
from .history_view import background
from .widgets import Button
from .care import service, alerts
from .reports import reports


def load_owner():
    return *history.catalog(), Book()


def reminders(win):
    if win.in_demo:
        alerts(win, *win.lab.catalog(), win.lab.book)
        return
    current = win.active

    def ready(data, error):
        if win.active is not current or win.sheet or win.in_demo:
            return
        if error:
            win.notify(error)
        else:
            alerts(win, *data)

    background(current, load_owner, ready)


def make(win, section, cards, records, book):
    sid = win.target_sid or (win.demo.session if win.demo else None)
    if not win.in_demo and section != "care":
        if win.selection.origin == "file" and sid == win.selection.sid:
            records = [win.selection.as_check()]
        elif sid is None or not any(r.session_id == sid and r.result for r in records):
            usable = [r for r in records if r.result]
            if usable:
                return choose_session(win, section, usable, sid)
            records = []
    if section == "care":
        car = win.target_car or (win.demo.vehicle_id if win.demo else None)
        return service(win, cards, records, book, car)
    if section == "reports":
        return reports(win, cards, records, book, sid)
    if section == "assistant":
        from .advice import assistant

        return assistant(win, cards, records, sid)
    from .systems import firmware

    return firmware(win, records, sid)


def section(win):
    key = win.page
    if key == "tune":
        from .virtual import configuration

        root = configuration(win)
    elif win.in_demo:
        root = make(win, key, *win.lab.catalog(), win.lab.book)
    else:
        root = W.QWidget()
        layout = column()
        root.setLayout(layout)
        waiting = paragraph("Открываем локальные данные…")
        layout.addWidget(waiting)

        def ready(data, error):
            if win.active is not root or win.in_demo:
                return
            if error:
                waiting.setText(error)
                return
            waiting.hide()
            cards, _, book = data
            win.owner_reminders = [
                (k, v, cards[v].name + " · " + j.name, text)
                for k, v, j, text in book.reminders(cards)
            ]
            win.shell.bell.update()
            child = make(win, key, *data)
            root.session_id = win.target_sid
            layout.addWidget(child)
            if key != "assistant":
                layout.addWidget(
                    Button(
                        "library",
                        "Учебная библиотека",
                        "folder",
                        lambda: win.library(key),
                        mode="link",
                    )
                )

        background(root, load_owner, ready)
    root.modern = True
    return root


def choose_session(win, key, records, sid):
    # Не подставляем последнюю проверку вместо выбранной, особенно после обрыва.
    root = page(
        win,
        PAGES[key][0],
        "Локальный журнал",
        Button("history", "История", "clock", lambda: win.navigate("history")),
    )
    body = panel(win, root, "Выберите сохранённую проверку", True)
    if sid is not None or win.selection.attempted:
        body.addWidget(
            paragraph(
                "Текущая проверка не содержит подходящих данных. Можно открыть другую запись."
            )
        )
    pick = select(
        "sessionChoice",
        {r.session_id: session_title(r) for r in records},
        records[0].session_id,
        "Сохранённая проверка",
    )
    body.addWidget(pick)
    detail = paragraph("", 14, "text")
    detail.setTextFormat(C.Qt.PlainText)

    def describe():
        record = records[pick.currentIndex()]
        if record.codes:
            detail.setText("Коды в этой записи · " + ", ".join(record.codes))
        else:
            detail.setText("Проверка откроется только в выбранном разделе.")

    pick.currentIndexChanged.connect(describe)
    describe()
    body.addWidget(detail)
    body.addWidget(
        Button(
            "openSelection",
            "Открыть проверку",
            "folder",
            lambda: win.extra(key, sid=pick.currentData()),
            mode="prime",
        )
    )
    if key == "reports":
        from .exchange import open_session

        body.addWidget(
            Button("importSession", "Открыть JSON", "folder", lambda: open_session(win))
        )
    if key == "assistant":
        from .codebook import lookup_button

        body.addWidget(lookup_button(win))
    root.body.addStretch()
    return root


def empty(win, key):
    root = page(
        win,
        PAGES[key][0],
        "Сначала выберите проверку двигателя.",
        Button("history", "История", "clock", lambda: win.navigate("history")),
    )
    root.body.addStretch()
    return root
