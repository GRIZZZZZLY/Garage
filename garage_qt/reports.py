"""Предпросмотр, печать и обмен. Один документ используется для трёх представлений."""

from PySide6 import QtGui as G, QtWidgets as W, QtCore as C
from garage import APP_NAME, __version__, brief, history, engine_log
from garage.usb_report import session_data
from garage.usb import UsbError
from garage.pids import PROTOCOLS
from .design import CheckBox
from .widgets import Button
from .dialogs import select, paragraph
from .section import session_title, page, buttons, save_file, tabs
from .exchange import export_json, open_session


def short_document(item):
    return brief.short_report(item)


def to_pdf(path, html):
    writer = G.QPdfWriter(str(path))
    writer.setCreator(f"{APP_NAME} {__version__}")
    writer.setPageSize(G.QPageSize(G.QPageSize.A4))
    writer.setResolution(150)
    doc = G.QTextDocument()
    doc.setHtml(html)
    writer.setTitle(doc.metaInformation(G.QTextDocument.DocumentTitle) or APP_NAME)
    doc.print_(writer)
    del writer
    if not path.exists() or path.stat().st_size < 500:
        raise UsbError("Не удалось подготовить PDF.")


def pair(win, item, records):
    sid, address = win.pairs.get(item.session_id, (None, None))
    address = address or item.result.blocks[0].address
    choices = [r for r in records if history.compatible(r, item, address)]
    return next(
        (r for r in choices if r.session_id == sid),
        max(choices, key=lambda x: x.time, default=None),
    ), address


def reports(win, cards, records, book, target):
    choices = {r.session_id: r for r in records if r.result}
    root = page(
        win,
        "Отчёты",
        "Автономная копия выбранной проверки",
        Button("importSession", "Открыть JSON", "folder", lambda: open_session(win)),
        Button("saveReport", "Сохранить HTML", "save", lambda: html(), mode="prime"),
    )
    if not win.expert:
        root.body.addWidget(
            Button(
                "backToCheck",
                "Вернуться к результату",
                "diag",
                lambda: win.navigate("diag"),
                mode="link",
            )
        )
    if not choices or (target is not None and target not in choices):
        root.body.addWidget(
            paragraph("Нет проверок с полученными показаниями или кодами.")
        )
        root.findChild(W.QAbstractButton, "saveReport").setEnabled(False)
        root.body.addWidget(
            Button(
                "reportHistory",
                "Открыть историю",
                "clock",
                lambda: win.navigate("history"),
            )
        )
        root.body.addStretch()
        return root
    current = target if target in choices else next(iter(choices))
    choice = select(
        "reportSelect",
        {sid: session_title(r) for sid, r in choices.items()},
        current,
        "Проверка",
    )
    shop = win.shop
    from .section import panel

    controls = panel(win, root, None, True)
    controls.setSpacing(16)
    area = W.QTextBrowser()
    area.setObjectName("report")
    area.setAccessibleName("Предварительный просмотр отчёта")
    area.setOpenExternalLinks(False)
    area.setOpenLinks(False)
    area.setStyleSheet(
        "QTextBrowser{background:#ffffff;color:#14202e;border-radius:12px;padding:12px;}"
    )
    area.setTextInteractionFlags(
        C.Qt.TextSelectableByMouse | C.Qt.TextSelectableByKeyboard
    )
    area.setVerticalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
    area.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
    area.document().documentLayout().documentSizeChanged.connect(
        lambda size: area.setFixedHeight(max(320, int(size.height()) + 38))
    )
    notes = CheckBox("Заметки")
    notes.setObjectName("incNotes")
    care = CheckBox("Обслуживание")
    care.setObjectName("incService")
    cost = CheckBox("Расходы")
    cost.setObjectName("incCosts")
    warning = paragraph(
        "Проверьте личные сведения в заметках перед отправкой.", height=24
    )
    context = paragraph("", tone="text")
    context.setObjectName("reportContext")

    def restore():
        flags = win.report_options.get(choice.currentData(), (False, False, False))
        for field, selected in zip((notes, care, cost), flags):
            field.blockSignals(True)
            field.setChecked(selected)
            field.blockSignals(False)
        refresh()

    def refresh():
        item = choices[choice.currentData()]
        win.report_options[item.session_id] = (
            notes.isChecked(),
            care.isChecked(),
            cost.isChecked(),
        )
        root.session_id = item.session_id
        win.target_sid = item.session_id
        title = "В отчёте — " + session_title(item)
        if win.in_demo:
            win.demo_report = item.session_id
            if win.demo and win.demo.session != item.session_id:
                title += f"\nВ диагностике — {win.demo.name} · {win.demo.stamp}"
            win.shell.refresh()
        elif win.selection.record is not None and win.selection.sid != item.session_id:
            from .study import stamp

            title += f"\nВ диагностике — № {win.selection.sid} · {stamp(win.selection.record)}"
        context.setText(title)
        context.setVisible(
            bool(win.demo and win.demo.session != item.session_id)
            or (not win.in_demo and win.selection.sid != item.session_id)
            or win.metrics.inner < 540
        )
        choice.setToolTip(choice.currentText())
        from .review import saved_review

        analysis, c = saved_review(win, item, records)
        linked = (
            book.entries(item.vehicle_id).get(c.event)
            if c.event and item.vehicle_id
            else None
        )
        from garage.review import event_stamp

        if linked and event_stamp(linked) != c.event_stamp:
            linked = None
        works = (
            [
                j
                for j in book.entries(item.vehicle_id).values()
                if item.time and j.day <= item.started[:10]
            ]
            if care.isChecked() or cost.isChecked()
            else []
        )
        root.html = (
            short_document(item)
            if win.short_report
            else brief.report(
                item,
                win.shop,
                notes.isChecked(),
                works if care.isChecked() else (),
                analysis=analysis,
                expenses=cost.isChecked(),
                event=linked if care.isChecked() else None,
                costs=works if cost.isChecked() and not care.isChecked() else (),
            )
        )
        warning.setText(
            (item.summary + " · " if item.status == "ok" else "")
            + (
                "Часть ответов не получена. Некоторые группы не прочитаны. "
                if item.status != "ok"
                else ""
            )
            + PROTOCOLS.get(item.protocol, "")
            + " · Проверьте личные сведения перед отправкой."
        )
        area.setHtml(root.html)
        area.verticalScrollBar().setValue(0)

    def switch(mode, *, refresh_document=True):
        win.short_report = mode == "short"
        win.shop = mode is True
        for field in (notes, care, cost):
            field.setVisible(not win.short_report)
        for button, active in (
            (owner, mode is False),
            (service, mode is True),
            (short, win.short_report),
        ):
            button.mode = "plain" if active else "ghost"
            button.setChecked(active)
            button.update()
        if refresh_document:
            refresh()

    def html():
        data = root.html
        save_file(
            win, "Garage Lab.html", lambda p: p.write_text(data, encoding="utf-8")
        )

    def printer():
        from PySide6.QtPrintSupport import QPrinter, QPrintDialog

        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageSize(G.QPageSize(G.QPageSize.A4))
        if QPrintDialog(printer, win).exec() == W.QDialog.Accepted:
            area.document().print_(printer)

    def export():
        item = choices[choice.currentData()]
        if win.in_demo:
            from .exchange import training_document

            doc = training_document(win.lab.record(item.session_id).kind)
        else:
            try:
                doc = session_data(engine_log.exact_session(item.session_id))
            except UsbError as exc:
                win.notify(str(exc))
                return
        save_file(win, "record.json", lambda path: export_json(path, doc))

    owner = Button(
        "report:owner",
        "Для владельца",
        "",
        lambda: switch(False),
        mode="ghost" if shop else "plain",
        height=37,
        width=130,
    )
    service = Button(
        "report:shop",
        "Для сервиса",
        "",
        lambda: switch(True),
        mode="plain" if shop else "ghost",
        height=37,
        width=111,
    )
    short = Button(
        "report:short", "Краткое заключение", "file", lambda: switch("short"), height=37
    )
    controls.addWidget(short)
    for button, selected in (
        (owner, not shop),
        (service, shop),
        (short, win.short_report),
    ):
        button.setCheckable(True)
        button.setChecked(selected)
    controls.addLayout(
        buttons(win, tabs(win, owner, service), None, notes, care, cost, limit=800)
    )
    controls.addWidget(choice)
    from .log_preview import button as log_button

    controls.addWidget(
        log_button(win, lambda: choices[choice.currentData()], records=records)
    )
    controls.addWidget(context)
    warning.setMinimumHeight(20)
    root.body.addWidget(warning)
    from .design import row

    paper = row(area)
    if win.metrics.inner > 970:
        paper.setContentsMargins(29, 0, 29, 0)
    root.body.addLayout(
        buttons(
            win,
            Button("exportSession", "Ответы JSON", "save", export),
            None,
            Button("print", "Печать", "print", printer),
            Button(
                "pdf",
                "PDF A4",
                "file",
                lambda: save_file(
                    win, "Garage Lab.pdf", lambda p: to_pdf(p, root.html)
                ),
            ),
        )
    )
    root.body.addLayout(paper)
    choice.currentIndexChanged.connect(restore)
    for signal in (notes.toggled, care.toggled, cost.toggled):
        signal.connect(refresh)
    if win.short_report:
        switch("short", refresh_document=False)
    restore()
    root.body.addStretch()
    return root
