"""Снимки мастера и результатов этапа 02. Запускать через qa.offline."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from qa.offline import install
from qa.qt_tests import C, G, W, ROOT, Window, Library, flush, THEMES
from qa.overview_views import bounds
from garage_qt.adapter import Waiting

OUT = ROOT / "tmp" / "garage-ui" / "02"
SCENES = {
    "adapter": "USB · шаг 1",
    "consent": "Согласие · шаг 2",
    "bluetooth": "Bluetooth Classic",
    "ble": "Bluetooth LE",
    "scenarios": "Демо-режим",
    "settings": "Настройки",
    "help": "Справка",
    "alerts": "Напоминания",
    "no-adapter": "Адаптер не найден",
    "no-ecu": "Нет ответа от ЭБУ",
    "partial": "Связь прервалась",
    "unknown": "Новый VIN",
    "no-vin": "VIN недоступен",
    "assign": "Привязка одной проверки",
    "conflict": "Разные VIN",
    "home": "Logan · два кода",
    "kalina": "Kalina · без кодов",
    "repaired": "Logan · после ремонта",
}
CASES = {
    "no-adapter": "absent",
    "no-ecu": "noecu",
    "repaired": "repair",
    "kalina": "ok",
    "unknown": "fresh",
    "no-vin": "missing",
    "assign": "missing",
    "conflict": "conflict",
    "partial": "partial",
}


def scene(win, key):
    if win.sheet:
        win.sheet.reject()
    win.lab.reset()
    win.enter_demo("logan")
    flush()
    if key in CASES:
        win.example(CASES[key])
        if key == "assign":
            win.car_info()
    elif key in ("adapter", "consent", "bluetooth", "ble"):
        win.disconnect_demo()
        win.wizard()
        if key in ("bluetooth", "ble"):
            win.sheet.actions[
                "transport:" + ("spp" if key == "bluetooth" else "ble")
            ].click()
        if key == "consent":
            win.sheet.actions["verify"].click()
            assert isinstance(win.sheet, Waiting)
            win.sheet.complete()
    elif key == "settings":
        win.navigate("settings")
    elif key == "help":
        win.help_page()
    elif key == "alerts":
        win.reminder()
    elif key == "scenarios":
        win.choose_demo()
    else:
        assert key == "home"
    flush()
    win.scroll.verticalScrollBar().setValue(0)
    if win.sheet:
        win.sheet.area.verticalScrollBar().setValue(0)
    flush()


def capture(win, path):
    path.parent.mkdir(exist_ok=True, parents=True)
    pixels = win.grab()
    if win.sheet:
        dlg = win.sheet
        layer = dlg.grab()
        assert layer.save(str(path.with_suffix(".dialog.png")))
        with G.QPainter(pixels) as p:
            p.drawPixmap(win.mapFromGlobal(dlg.mapToGlobal(C.QPoint())), layer)
    assert pixels.save(str(path))


def main():
    install()
    results = {}
    with (
        TemporaryDirectory(dir=ROOT / "tmp") as tmp,
        closing(Library(Path(tmp) / "training.sqlite3")) as lib,
        patch("garage.engine_log.DATABASE", Path(tmp) / "engine.sqlite3"),
        patch(
            "garage.usb.import_module", side_effect=AssertionError("USB запрещён")
        ) as driver,
    ):
        win = Window(lib, Path(tmp) / "display.ini")
        win.setAttribute(C.Qt.WA_DontShowOnScreen)
        win.show()
        flush()
        dpr = win.devicePixelRatioF()
        dest = OUT / ("qt" if dpr == 1 else f"scale-{round(dpr * 100)}")
        for size in (
            [(1366, 768), (1280, 800), (1440, 900), (1093, 614), (911, 512), (390, 844)]
            if dpr == 1
            else [(round(1366 / dpr), round(768 / dpr))]
        ):
            win.resize(*size)
            flush()
            primary = size == (1366, 768)
            for key in (
                SCENES
                if primary
                else ("adapter", "consent", "settings", "scenarios", "partial")
            ):
                scene(win, key)
                name = f"{size[0]}x{size[1]}/{key}"
                assert win.size().toTuple() == size
                assert not win.scroll.horizontalScrollBar().maximum(), name
                if win.sheet:
                    assert not win.sheet.area.horizontalScrollBar().maximum(), name
                capture(win, dest / (name + ".png"))
                results[name] = bounds(win)
                print(
                    name,
                    win.sheet.area.verticalScrollBar().maximum() if win.sheet else "-",
                )
                if win.sheet:
                    win.sheet.reject()
                    flush()
        if dpr == 1:
            win.resize(1366, 768)
            win.leave_demo()
            win.lab.reset()
            flush()
            win.connection()
            flush()
            capture(win, OUT / "entry.png")
            win.sheet.actions["connect"].click()
            flush()
            win.sheet.actions["verify"].click()
            win.sheet.complete()
            win.sheet.actions["read"].click()
            win.sheet.complete()
            flush()
            assert win.lab.live == win.active.session_id
            win.connection()
            flush()
            capture(win, OUT / "connected.png")
            win.sheet.reject()
            win.navigate("settings")
            win.active.findChild(W.QAbstractButton, "resetConfirm").click()
            flush()
            capture(win, OUT / "reset.png")
            win.sheet.reject()
            for theme, folder in zip(THEMES[1:], ("day", "night")):
                win.change_theme(theme)
                for key in ("settings", "adapter", "consent"):
                    scene(win, key)
                    capture(win, OUT / folder / (key + ".png"))
                    if win.sheet:
                        win.sheet.reject()
                        flush()
        win.close()
        driver.assert_not_called()
    (dest / "measurements.json").write_text(
        json.dumps({"measurements": results}, indent=1), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
