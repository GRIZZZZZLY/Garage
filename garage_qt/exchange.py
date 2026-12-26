"""Внешний файл остаётся отдельным от проверок владельца."""

import json
from pathlib import Path
from PySide6 import QtWidgets as W
from garage.usb import UsbError
from garage.usb_report import render
from .dialogs import Dialog
from .design import column, text_area

from garage.json_file import read_json
from .demo_data import build, EXTRA, EXAMPLES


def training_document(kind):
    raw, additional = build(kind)
    return dict(
        format="garage.session.v1",
        source="fixture",
        scenario=kind,
        record=raw,
        model=dict(zip(EXTRA, additional)),
    )


def describe(doc):
    if doc.get("format") != "garage.session.v1":
        return render(doc)
    kind = doc.get("scenario")
    if kind not in (
        "log",
        "ok",
        "partial",
        "prior",
        "repair",
        "clean",
        "fresh",
        "missing",
        "conflict",
        *(k for k in EXAMPLES if k != "setup"),
    ):
        raise UsbError("Неизвестный сценарий.")
    expected = training_document(kind)
    if json.dumps(doc, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise UsbError("Данные сценария не совпадают с учебной записью.")
    return (
        render(doc["record"])
        + "\nДополнительные учебные значения\n"
        + "\n".join(
            k + " · " + (str(v) + " " + EXTRA[k] if v is not None else "Нет данных")
            for k, v in expected["model"].items()
        )
    )


def read_session(path):
    try:
        doc = read_json(path, max_bytes=131072)
        return doc, "Из файла · без подключения к автомобилю\n" + describe(doc)
    except (ValueError, OSError, RecursionError):
        raise UsbError("Не удалось проверить файл сеанса.") from None


def export_json(path, doc):
    before = describe(doc)
    with path.open("x", encoding="utf-8") as file:
        json.dump(doc, file, ensure_ascii=False, indent=2)
    copy, _ = read_session(path)
    if copy != doc or describe(copy) != before:
        raise UsbError("Не удалось проверить сохранённые ответы.")


def open_session(win):
    path = W.QFileDialog.getOpenFileName(
        win, "Открыть запись OBD-II", "", "JSON (*.json)"
    )[0]
    if not path:
        return
    try:
        _, text = read_session(Path(path))
    except UsbError as exc:
        win.notify(str(exc))
        return
    dlg = Dialog(win, "Из файла · без записи в журнал", wide=True)
    view = text_area(380)
    view.setPlainText(text)
    dlg.present(column(view), 580)
