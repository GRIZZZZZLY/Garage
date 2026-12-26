"""Проверка 48 состояний окна по списку из комплекта этапа 13."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from qa.offline import install
from qa.qt_tests import C, W, ROOT, Window, Library, flush, THEMES
from qa import connection_views as conn, diagnosis_views as diag, history_views as hist
from qa.overview_views import bounds

OUT = ROOT / "tmp" / "garage-ui" / "13"


def click(win, key):
    if win.sheet:
        b = win.sheet.actions.get(key) or win.sheet.findChild(W.QAbstractButton, key)
        assert b and b.isEnabled(), key
        b.click()
    else:
        button = win.active.findChild(W.QAbstractButton, key)
        assert button and button.isEnabled(), key
        button.click()
    flush()


def scene(win, key):
    if win.sheet:
        win.sheet.reject()
    win.change_theme(THEMES[0])
    win.shop = False
    win.chats.clear()
    if key == "unplugged":
        win.leave_demo()
        win.navigate("home")
    elif key in hist.SCENES:
        hist.scene(win, key)
    elif key in conn.SCENES:
        conn.scene(win, key)
    elif key in diag.SCENES:
        diag.scene(win, key)
    elif key == "extended":
        diag.scene(win, "systems")
        click(win, "extended")
        click(win, "doExtended")
    else:
        conn.scene(win, "home")
        if key in ("night", "day"):
            win.change_theme(THEMES[1 if key == "day" else 2])
        elif key in ("gap", "monitor", "overlay", "mark"):
            if key == "gap":
                win.example("partial")
            win.navigate("monitor")
            flush()
            if key == "overlay":
                second = win.active.findChild(W.QComboBox, "second")
                second.setCurrentIndex(second.findData(2))
            if key == "mark":
                click(win, "mark")
        elif key in ("service", "new-job"):
            win.navigate("care")
            if key == "new-job":
                click(win, "newJob")
        elif key in ("owner", "workshop"):
            win.navigate("reports")
            if key == "workshop":
                click(win, "report:shop")
        elif key in ("config", "cluster", "preview", "versions", "backups"):
            win.training_config.clear()
            win.config_tab = "functions"
            win.navigate("tune")
            if key == "backups":
                click(win, "config:copies")
            if key in ("cluster", "preview", "versions"):
                click(win, "setting:trip")
                if key != "versions":
                    click(win, "setting:clock")
                if key == "cluster":
                    click(win, "setting:temp")
                else:
                    click(win, "preview")
                    if key == "versions":
                        click(win, "apply")
                        click(win, "config:journal")
        elif key == "firmware":
            win.navigate("fw")
        elif key in ("assistant", "answer"):
            win.pending_question = "P0301" if key == "answer" else ""
            win.navigate("assistant")
        else:
            raise ValueError(key)
    flush()
    win.scroll.verticalScrollBar().setValue(0)
    if win.sheet and hasattr(win.sheet, "area"):
        win.sheet.area.verticalScrollBar().setValue(0)
    flush()


def main():
    import sys

    install()
    errors = []
    sys.excepthook = lambda kind, exc, tb: errors.append(str(exc))
    results = {}
    refs = json.loads((OUT / "ref" / "measurements.json").read_text(encoding="utf-8"))[
        "measurements"
    ]
    keys = [key.split("/")[-1] for key in refs]
    assert len(set(keys)) == len(keys) == 48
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
        size = round(1366 / dpr), round(768 / dpr)
        win.resize(*size)
        flush()
        for key in sorted(keys, key=lambda key: key == "versions"):
            name = f"{size[0]}x{size[1]}/{key}"
            print(name, flush=True)
            scene(win, key)
            assert win.size().toTuple() == size
            for node in (win.scroll, getattr(win.sheet, "area", None)):
                if node and node.horizontalScrollBar().maximum():
                    errors.append((key, node.horizontalScrollBar().maximum()))
            conn.capture(win, dest / (name + ".png"))
            results[name] = bounds(win)
            for anchor, obj in (
                ("chart", "plot"),
                ("preview", "cluster"),
                ("report", "report"),
            ):
                child = win.active.findChild(W.QWidget, obj)
                if child and child.isVisible():
                    pos = child.mapTo(win, C.QPoint())
                    results[name]["elements"][anchor] = {
                        "rect": [pos.x(), pos.y(), child.width(), child.height()]
                    }
            if win.sheet:
                win.sheet.reject()
                flush()
        win.close()
        driver.assert_not_called()
    (dest / "measurements.json").write_text(
        json.dumps({"measurements": results}, indent=1), encoding="utf-8"
    )
    assert not errors, errors


if __name__ == "__main__":
    main()
