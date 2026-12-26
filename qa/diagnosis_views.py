"""Снимки диагностики по адресам для этапа 03. Запускать через qa.offline."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from qa.offline import install
from qa.qt_tests import C, ROOT, Window, Library, flush, THEMES
from qa.overview_views import bounds
from qa.connection_views import capture

OUT = ROOT / "tmp" / "garage-ui" / "03"
SCENES = {
    "codes": "Ошибки",
    "values": "Параметры",
    "systems": "Системы и тесты",
    "log": "Журнал",
    "freeze": "P0301 · стоп-кадр",
    "pending": "P0133 · ожидает подтверждения",
}


def scene(win, key):
    if win.sheet:
        win.sheet.reject()
    win.lab.reset()
    win.example({"kalina": "ok", "partial": "partial"}.get(key, "log"))
    if key not in ("freeze", "pending"):
        win.navigate("diag")
    if key in ("freeze", "pending"):
        flush()
        win.issue(win.demo.issues[int(key == "pending")])
    elif key in ("values", "log", "systems", "second"):
        win.active.change(
            "values" if key == "second" else key, "7E9" if key == "second" else None
        )
    flush()
    win.scroll.verticalScrollBar().setValue(0)
    if win.sheet:
        win.sheet.area.verticalScrollBar().setValue(0)
    flush()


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
            for key in (*SCENES, "second", "kalina", "partial") if primary else SCENES:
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
            for theme, folder in zip(THEMES[1:], ("day", "night")):
                win.change_theme(theme)
                for key in ("codes", "values", "log", "systems"):
                    scene(win, key)
                    capture(win, OUT / folder / (key + ".png"))
        win.close()
        driver.assert_not_called()
    (dest / "measurements.json").write_text(
        json.dumps({"measurements": results}, indent=1), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
