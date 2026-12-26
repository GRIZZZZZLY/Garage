"""Общие элементы рабочих страниц Garage Lab."""

from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W
from garage.usb import UsbError
from garage.json_file import check_local
from .design import row, column, label
from .dialogs import fields_style, paragraph, Dialog, frame
from .overview import Hero, Panel
from .widgets import Ink, widget


def session_title(item):
    """Номер различает прочитанные за одну минуту проверки. Не меняет источник."""
    if item.origin != "journal":
        return f"{item.name} · {item.display_date}"
    from .history_view import summary

    return f"№ {item.session_id} · {item.name} · {item.display_date} · {summary(item)}"


def buttons(win, *items, limit=620):
    return (column if win.metrics.inner < limit else row)(*items)


def tabs(win, *items):
    group = frame(row(*items, gap=5), "tabs", 4)
    t = win.theme
    group.setStyleSheet(
        f"QFrame#tabs{{background:{t.field};border:1px solid {t.stroke};border-radius:12px;}}"
    )
    group.setFixedSize(sum(b.width() for b in items) + 10 + 5 * (len(items) - 1), 47)
    return group


class Page(W.QWidget):
    body: W.QVBoxLayout
    hero: Hero
    session_id: int | str | None
    modern: bool

    def __init__(self, win):
        super().__init__()
        self.owner = win

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Полоса прокрутки входит в правое поле, ширина колонок сохраняется.
        m = self.owner.metrics
        gutter = m.gutter
        loss = max(0, min(gutter // 2, self.owner.scroll.width() - self.width()))
        self.body.setContentsMargins(gutter, 20 if m.compact else 24, gutter - loss, 38)


def page(win, title, subtitle, *actions):
    root = Page(win)
    root.setObjectName("base")
    root.setAttribute(C.Qt.WA_StyledBackground)
    root.setStyleSheet(fields_style(win.theme))
    m = win.metrics
    body = root.body = column(gap=m.gap)
    body.setContentsMargins(m.gutter, 20 if m.compact else 24, m.gutter, 38)
    root.setLayout(body)
    heading = column(
        Ink(title, 27, 34, "text", True, -1.1), paragraph(subtitle, height=21), gap=5
    )
    if actions and 490 <= m.inner < 800:
        body.addLayout(column(heading, row(*actions, None)))
    else:
        body.addLayout(
            buttons(win, heading, *actions, limit=800) if actions else heading
        )
    if win.demo:
        root.session_id = win.demo.session
    return root


def split(win, root):
    m = win.metrics
    wide = m.inner >= 935
    sides = []
    for name in ("firstColumn", "secondColumn"):
        side = widget(column(gap=m.gap), name)
        side.body = side.layout()
        side.body.setAlignment(C.Qt.AlignTop)
        sides.append(side)
    if wide:
        root.body.addLayout(row((sides[0], 156), (sides[1], 100), gap=16))
    else:
        root.body.addLayout(column(*sides, gap=m.gap))
    return sides


def panel(win, root, title, first=False):
    p = Panel(win.metrics, title, name="firstPanel" if first else "")
    root.body.addWidget(p)
    p.body.setSpacing(9)
    return p.body


def save_file(win, name, write):
    path = W.QFileDialog.getSaveFileName(
        win, "Сохранить в новый файл", name, "Файл (*." + name.split(".")[-1] + ")"
    )[0]
    if not path:
        return
    try:
        p = Path(path)
        check_local(p)
        if p.exists():
            raise UsbError("Выберите новое имя. Существующий файл сохранён.")
        write(p)
        win.notify("Сохранено · " + p.name)
    except (OSError, ValueError, UsbError) as exc:
        win.notify(
            str(exc)
            if isinstance(exc, UsbError)
            else "Не удалось записать файл. Проверьте путь и права."
        )


def form(
    win, title, body, save, height=440, caption="Сохранить", *, wide=False, width=155
):
    dlg = Dialog(win, title, wide=wide)
    error = label("", "warn", True)
    error.hide()
    stack = column(body, error, gap=0)

    def commit():
        if win.sheet is not dlg:
            return
        try:
            after = save()
        except (ValueError, UsbError, OSError) as exc:
            error.setText(
                str(exc) if not isinstance(exc, OSError) else "Ошибка записи."
            )
            error.show()
            dlg.area.ensureWidgetVisible(error)
            return
        dlg.accept()
        if after:
            after()

    dlg.footer(stack, "save", caption, "check", commit, width, validate=True)
    dlg.present(stack, height)
    if wide and dlg.height() < height:
        stack.setContentsMargins(dlg.pad, dlg.pad, dlg.pad - 10, dlg.pad)
    return dlg


def field(key, name, value="", limit=45):
    item = W.QLineEdit(str(value))
    item.setObjectName(key)
    item.setAccessibleName(name)
    item.setMaxLength(limit)
    return item, column(Ink(name, 13, 20, bold=True), item, gap=6)
