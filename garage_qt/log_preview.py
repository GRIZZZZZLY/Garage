"""Предпросмотр из снимка текущей проверки, без доступа к устройствам."""

from dataclasses import replace
from pathlib import Path
from threading import Event

from PySide6 import QtCore as C
from PySide6 import QtWidgets as W
from shiboken6 import isValid

from garage import diagnostic_log as log
from garage import history, review, review_store
from garage.json_file import check_local

from .design import CheckBox, column, row
from .dialogs import Dialog, expand, paragraph, select
from .history_view import background
from .widgets import Button


def clipboard(text):
    # Один вызов записи. Даже для проверки никогда не читаем содержимое буфера.
    clip = W.QApplication.clipboard()
    if not clip:
        raise OSError()
    clip.setText(text)
    if (
        not clip.ownsClipboard()
        and C.QOperatingSystemVersion.currentType() == C.QOperatingSystemVersion.Windows
    ):
        # Windows не предоставляет надёжного ownsClipboard через Qt.
        import ctypes

        owner = ctypes.windll.user32.GetClipboardOwner
        owner.restype = ctypes.c_void_p
        handle = owner()
        pid = ctypes.c_ulong()
        import os

        if (
            not handle
            or not ctypes.windll.user32.GetWindowThreadProcessId(
                ctypes.c_void_p(handle), ctypes.byref(pid)
            )
            or pid.value != os.getpid()
        ):
            raise OSError()


def item_for(win, study):
    if study.origin == "demo":
        return win.lab.check(study.session)
    if study.origin == "journal":
        return history.check_from_row(study.record)
    return history.Check(
        study.session,
        None,
        study.caption,
        "",
        study.result.source,
        "file",
        "none",
        study.result.status,
        None,
        "",
        study.result.protocol,
        study.result,
        origin="file",
    )


def button(win, get, **options):
    return Button("aiLog", log.LABEL, "file", lambda: open_log(win, get(), **options))


def open_log(
    win,
    item=None,
    *,
    study=None,
    focus="",
    interval=(),
    context=None,
    doc=None,
    records=None,
    previous=None,
    entry=None,
):
    if study:
        item = item_for(win, study)
    if entry:
        item = entry.item
    if item is None and doc is not None:
        try:
            entry = log.trace_entry(doc, demo=win.in_demo)
        except Exception:
            win.notify(log.BLOCKED)
            return
        item = entry.item
    if not item:
        win.notify("Откройте запись или завершите проверку, чтобы подготовить журнал.")
        return
    if win.sheet:
        parent = win.sheet
        parent.hide()
        parent.shade.hide()
        win.sheet = None

        def back():
            if isValid(parent):
                win.sheet = parent
                parent.shade.show()
                parent.shade.raise_()
                parent.show()
                parent.raise_()
    else:
        back = None
    dlg = LogPreview(win, item, entry, focus, interval, context, doc, records, previous)
    if back:
        dlg.finished.connect(back)
    return dlg


def signature(w):
    return (
        w.in_demo,
        getattr(w.demo, "session", None),
        w.selection.ticket,
        w.selection.sid,
        w.selection.vehicle,
        w.target_sid,
        w.target_car,
        w.generation,
        w.page,
        w.private,
        id(w.active),
        id(w.adapter),
    )


class LogPreview(Dialog):
    def __init__(
        self, w, item, entry, focus, interval, context, doc, records, previous
    ):
        super().__init__(w, "Журнал для внешнего ИИ", wide=True)
        self.token = signature(w)
        self.stop = Event()
        self.item = item
        self.entry = entry
        self.focus = focus
        self.interval = interval
        self.context = (
            context or w.demo_reviews.get(item.session_id)
            if item.origin == "demo"
            else context
        )
        self.doc = doc
        self.payload = None
        self.others = {}
        self.prior_id = (
            previous
            or (self.context.previous if self.context else None)
            or w.pairs.get(item.session_id, (None,))[0]
        )
        self.demo_contexts = dict(w.demo_reviews)
        self.source = paragraph("")
        self.source.setTextFormat(C.Qt.PlainText)
        self.volume = paragraph("Подготавливаем журнал…", 14, "text")
        privacy = "Garage Lab ничего не отправляет. Текст может попасть в историю буфера обмена. Вставляйте его только в сервис, которому доверяете."
        self.alert = paragraph(
            "Буфер обмена доступен другим приложениям. Возможна синхронизация.",
            13,
            "amber",
        )
        self.alert.setObjectName("clipboardWarning")
        self.alert.setStyleSheet(f"font-size:13px;color:{w.theme.amber};")
        self.alert.setToolTip(privacy)
        self.intro = CheckBox("Включить просьбу об объяснении")
        self.intro.setChecked(True)
        self.intro.setObjectName("logIntro")
        self.scope = select(
            "scope", {"one": "Текущая проверка"}, "one", "Состав журнала"
        )
        self.list = W.QListWidget()
        self.list.setAccessibleName("Выбрать ещё записи")
        self.list.setMaximumHeight(145)
        self.list.hide()
        self.list.setStyleSheet(
            "QListWidget{background:"
            + w.theme.bg
            + ";color:"
            + w.theme.text
            + ";border:0;}"
        )
        self.preview = W.QPlainTextEdit()
        self.preview.setObjectName("logPreview")
        self.preview.setAccessibleName("Точный текст журнала")
        self.preview.setReadOnly(True)
        self.preview.setContextMenuPolicy(C.Qt.NoContextMenu)
        self.preview.setTextInteractionFlags(C.Qt.NoTextInteraction)
        self.preview.setFocusPolicy(C.Qt.StrongFocus)
        self.preview.setTabChangesFocus(True)
        self.preview.setMinimumHeight(76)
        self.preview.setStyleSheet(
            "QPlainTextEdit{border:2px solid transparent;padding:8px;background:"
            + w.theme.bg
            + ";color:"
            + w.theme.text
            + ";font:13px 'Consolas';} QPlainTextEdit:focus {border:2px solid "
            + w.theme.sky
            + ";}"
        )
        self.part = select("part", {0: "Весь журнал"}, 0, "Часть журнала")
        self.part.hide()
        self.copy_part = Button(
            "copyPart", "Копировать часть", "file", lambda: self.copy(True)
        )
        self.copy_part.hide()
        self.copy_all = Button(
            "copyAll", "Скопировать всё", "file", self.copy, mode="prime"
        )
        self.txt = Button("saveLog", "Сохранить полный TXT", "save", self.save)
        self.message = paragraph("", 13, "text")
        self.message.setTextFormat(C.Qt.PlainText)
        self.message.hide()
        line = column if self.narrow else row
        body = column(
            self.scope,
            self.list,
            self.source,
            self.intro,
            self.volume,
            paragraph(
                "Что войдёт · ответы, состояния, весь доступный ряд и метки.\nЧто исключено · личные сведения, идентификаторы, заметки и расходы. Проверьте текст перед передачей."
            ),
            line(self.part, self.copy_part),
            paragraph(privacy),
            gap=10,
        )
        self.footer_layout = column(
            (self.preview, 1),
            self.alert,
            self.message,
            line(expand(self.copy_all), expand(self.txt)),
            gap=6,
        )
        self.footer_layout.setContentsMargins(self.pad, 8, self.pad, 10)
        self.part.currentIndexChanged.connect(self.page_text)
        self.intro.toggled.connect(self.prepare)
        self.scope.currentIndexChanged.connect(self.prepare)
        self.list.itemChanged.connect(self.prepare)
        self.watch = C.QTimer(self)
        self.watch.timeout.connect(self.valid)
        self.watch.start(120)
        self.finished.connect(self.closed)
        self.present(body, 890)
        self.area.setAccessibleName("Состав и параметры журнала")
        self.area.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
        self.area.setMinimumHeight(70)
        self.dialog_layout.setStretchFactor(self.footer_layout, 1)
        self.area.setMaximumHeight(max(90, min(320, round(self.height() * 0.43))))
        for btn in (self.copy_all, self.copy_part):
            btn.setAccessibleDescription(self.alert.text())
        if (
            records is None
            and item.origin == "demo"
            and item.session_id in w.lab.sources
        ):
            records = w.lab.catalog()[1]
        if records is None and item.origin == "journal" and item.vehicle_id:

            def choices():
                try:
                    return history.catalog()[1], context or review_store.load(item)
                except Exception:
                    return [], context

            def ready(value, error):
                if not value or not self.valid():
                    return
                rows, self.context = value
                if not self.prior_id and self.context:
                    self.prior_id = self.context.previous
                self.options(rows)

            background(self, choices, ready)
        else:
            self.options(records or [])
        self.prepare()

    def closed(self):
        self.stop.set()
        self.watch.stop()
        self.payload = None

    def options(self, records):
        for r in records:
            if r.session_id != self.item.session_id and log.together(self.item, r):
                self.others[r.session_id] = r
        if self.prior_id in self.others and review.eligible(
            self.others[self.prior_id], self.item
        ):
            self.scope.addItem("Обе проверки · До и После", "pair")
        if self.others:
            self.scope.addItem("Выбрать ещё записи", "some")
            self.scope.addItem(
                f"Все проверки этой машины · {len(self.others) + 1}", "all"
            )
            with C.QSignalBlocker(self.list):
                for r in self.others.values():
                    opt = W.QListWidgetItem(self.description(r))
                    opt.setCheckState(C.Qt.Unchecked)
                    opt.setData(C.Qt.UserRole, r.session_id)
                    self.list.addItem(opt)
            if self.context and self.context.trace in self.others:
                self.prepare()

    def description(self, r):
        return (
            r.display_date
            + " · "
            + log.KINDS.get(r.kind, "запись")
            + (" · № " + str(r.session_id) if type(r.session_id) is int else "")
        )

    def valid(self):
        if signature(self.win) == self.token and self.win.sheet is self:
            return True
        self.watch.stop()
        self.stop.set()
        self.reset("Источник изменился. Откройте журнал заново.")
        return False

    def reset(self, message):
        self.payload = None
        self.preview.clear()
        self.part.hide()
        self.copy_part.hide()
        self.copy_all.setEnabled(False)
        self.txt.setEnabled(False)
        self.message.hide()
        self.volume.setText(message)

    def prepare(self, *_):
        if not self.valid():
            return
        self.stop.set()
        stop = self.stop = Event()
        self.reset("Проверяем состав и готовим текст…")
        mode = self.scope.currentData()
        self.list.setVisible(mode == "some")
        items = [self.item]
        if mode == "all":
            items.extend(self.others.values())
        if mode == "some":
            for i in range(self.list.count()):
                opt = self.list.item(i)
                if opt.checkState() == C.Qt.Checked:
                    items.append(self.others[opt.data(C.Qt.UserRole)])
        if mode == "pair":
            items.insert(0, self.others[self.prior_id])
        if (
            mode == "one"
            and self.context
            and self.context.trace in self.others
            and review_store.associated(self.item, self.others[self.context.trace])
        ):
            items.append(self.others[self.context.trace])
        prefix = {
            "file": "Файл",
            "demo": "Учебные данные",
            "journal": "USB",
            "attempt": "Попытка",
        }[self.item.origin]
        if self.entry and self.entry.adapter and self.entry.adapter.source == "model":
            prefix = "Программная модель · синтетические данные"
        self.source.setText(
            prefix
            + " · выбрано "
            + str(len(items))
            + "\n"
            + "\n".join(f"A{i} · {self.description(r)}" for i, r in enumerate(items, 1))
        )
        intro = self.intro.isChecked()
        entry, doc, ctx, anchor, demo, focus, interval = (
            self.entry,
            self.doc,
            self.context,
            self.item,
            self.demo_contexts,
            self.focus,
            self.interval,
        )

        def worker():
            entries = []
            for n, r in enumerate(items, 1):
                if stop.is_set():
                    return None
                try:
                    x = ctx if r is anchor else None
                    if x is None and r.origin == "demo":
                        x = demo.get(r.session_id)
                    if mode == "pair" and ctx and ctx.previous == r.session_id:
                        x = replace(
                            x or review_store.load(r),
                            phase=ctx.first_phase,
                            mode=ctx.first_mode,
                        )
                    e = entry if entry and r is anchor else log.load(r, x)
                    if (
                        doc is not None
                        and r is anchor
                        and (not ctx or not ctx.trace or ctx.trace == r.session_id)
                    ):
                        e = replace(e, trace=doc)
                    if len(items) > 1:
                        log.render([e], cancel=stop.is_set)
                    entries.append(e)
                except Exception:
                    return f"Запись A{n}. " + log.BLOCKED
            try:
                return log.render(
                    entries,
                    intro=intro,
                    focus=focus,
                    interval=interval,
                    pair=mode == "pair",
                    cancel=stop.is_set,
                )
            except Exception:
                return log.BLOCKED

        def ready(result, error):
            if stop.is_set() or not self.valid():
                return
            if not isinstance(result, log.Export):
                self.reset(result or log.BLOCKED)
                return
            self.payload = result
            c = result.counts
            self.volume.setText(
                f"Сеансов {c['сеансы']} · событий {c['события']} · точек {c['точки']} · строк {len(result.text.splitlines())} · {len(result.text.encode())} байт"
            )
            multi = len(result.parts) > 1
            with C.QSignalBlocker(self.part):
                self.part.clear()
                for i in range(len(result.parts)):
                    self.part.addItem(f"Часть {i + 1} из {len(result.parts)}", i)
            self.part.setVisible(multi)
            self.copy_part.setVisible(multi)
            self.page_text()
            self.copy_all.setEnabled(True)
            self.txt.setEnabled(True)

        background(self, worker, ready)

    def page_text(self):
        if self.payload:
            self.preview.setPlainText(self.payload.parts[self.part.currentIndex()])

    def tell(self, s):
        self.message.setText(s)
        self.message.show()

    def copy(self, part=False):
        if not self.valid() or not self.payload:
            return
        try:
            clipboard(
                self.payload.parts[self.part.currentIndex()]
                if part
                else self.payload.text
            )
        except Exception:
            self.tell(
                "Не удалось скопировать. Повторите попытку или сохраните полный TXT."
            )
            return
        c = self.payload.counts
        self.tell(
            f"Часть {self.part.currentIndex() + 1} из {len(self.payload.parts)} скопирована."
            if part
            else f"Скопировано. Откройте выбранный ИИ и вставьте текст. Свой вопрос можно добавить там. Сеансов {c['сеансы']}, точек {c['точки']}."
        )

    def save(self):
        if not self.valid() or not self.payload:
            return
        data = self.payload
        path, _ = W.QFileDialog.getSaveFileName(
            self, "Сохранить полный журнал", "Garage Lab-log.txt", "Текст UTF-8 (*.txt)"
        )
        if not path or not self.valid() or data is not self.payload:
            return
        try:
            target = Path(path)
            check_local(target)
            if target.suffix.lower() != ".txt":
                raise ValueError
            out = C.QSaveFile(str(target))
            raw = data.text.encode("utf-8")
            if (
                not out.open(C.QIODevice.WriteOnly)
                or out.write(raw) != len(raw)
                or not out.commit()
            ):
                raise OSError
        except Exception:
            self.tell("Не удалось сохранить TXT. Выберите доступную локальную папку.")
        else:
            self.tell("Полный TXT сохранён.")
