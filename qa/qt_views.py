"""Снимки настоящих окон на одной учебной записи, с временными базами."""

import tempfile
from pathlib import Path
from unittest.mock import patch
from contextlib import closing

from garage.library import Library, ROOT
from .qt_tests import C, THEMES, Window, flush


def render():
    with (
        tempfile.TemporaryDirectory(dir=ROOT) as folder,
        closing(Library(Path(folder) / "training.sqlite3")) as db,
        patch("garage.engine_log.DATABASE", Path(folder) / "engine.sqlite3"),
        patch(
            "garage.usb.import_module", side_effect=AssertionError("USB запрещён")
        ) as driver,
    ):
        window = Window(db, Path(folder) / "display.ini")
        window.setAttribute(C.Qt.WA_DontShowOnScreen)
        window.resize(1280, 820)
        window.show()

        def take(name, widget=window):
            flush()
            path = ROOT / "tmp" / "garage-ui" / ("legacy-" + name + ".png")
            path.parent.mkdir(parents=True, exist_ok=True)
            if not widget.grab().save(str(path)):
                raise OSError("Не удалось сохранить снимок")
            print(path.name, widget.width(), widget.height())

        take("main")
        window.navigate("history")
        window.active.example()
        take("example")
        window.open_usb()
        take("usb", window.adapter)
        window.adapter.reject()
        window.navigate("monitor")
        for theme, name in zip(THEMES, ("garage", "day", "night")):
            window.change_theme(theme)
            take(name)
        window.change_theme(THEMES[1])
        window.navigate("diag")
        take("diagnostics")
        window.navigate("reports")
        for i, k in enumerate(("pending", "stored")):
            choice, sec = window.active.selectors[i]
            choice.setCurrentIndex(
                next(j for j, t in enumerate(window.car.trips()) if t["scenario"] == k)
            )
            window.active.select(i)
            sec.setCurrentIndex(29 + i)
        window.active.refresh()
        take("reports")
        window.change_theme(THEMES[0])
        window.navigate("monitor")
        window.choose(
            next(t["id"] for t in window.car.trips() if t["scenario"] == "timeout")
        )
        take("gap")
        window.close()
        driver.assert_not_called()


if __name__ == "__main__":
    render()
