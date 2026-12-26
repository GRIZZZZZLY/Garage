"""Снимки живых виджетов. От эталона не зависят ни размеры слоёв, ни выбор координат."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from qa.offline import install
from qa.qt_tests import C, W, ROOT, THEMES, Window, Library, flush

SIZES = [
    (1366, 768),
    (1280, 800),
    (1440, 900),
    (1093, 614),
    (911, 512),
    (1920, 1080),
    (1024, 640),
    (960, 600),
    (900, 700),
    (768, 820),
    (390, 844),
]
SCENES = ("unplugged", "home", "kalina", "day", "night")


def bounds(win):
    elements = {}

    def add(key, node, rect=None):
        if not node or not node.isVisible():
            return
        origin = node.mapTo(win, C.QPoint())
        rect = C.QRectF(node.rect()) if rect is None else rect
        rect.translate(origin)
        elements[key] = {"rect": [round(x, 2) for x in rect.getRect()]}

    add("rail", win.shell.rail)
    add("navActive", win.tabs[win.page])
    add("navBottom", win.shell.bottom)
    add("top", win.shell.top)
    for name in (
        "hero",
        "heroTitle",
        "primary",
        "secondary",
        "metrics",
        "firstMetric",
        "firstColumn",
        "secondColumn",
        "firstPanel",
        "tabs",
    ):
        add(name, win.active.findChild(W.QWidget, name))
    hero = getattr(win.active, "hero", None)
    if hero:
        add("car" if win.demo and win.demo.linked else "adapter", hero, hero.art_rect())
    dialog = win.sheet
    if dialog:
        for key, node in (
            ("modal", dialog),
            ("tabs", getattr(dialog, "tabs", None)),
            (
                "dialogPrimary",
                next(
                    (
                        b
                        for b in dialog.actions.values()
                        if getattr(b, "mode", "") == "prime"
                    ),
                    None,
                ),
            ),
        ):
            if node and node.isVisible():
                pos = win.mapFromGlobal(node.mapToGlobal(C.QPoint()))
                elements[key] = {
                    "rect": [pos.x(), pos.y(), node.width(), node.height()]
                }
    issue = win.active.findChild(W.QWidget, "issue:P0301")
    if issue:
        add("firstCode", issue, issue.tile_rect())
    return {"inner": [win.width(), win.height()], "elements": elements}


def main():
    install()
    dest = ROOT / "tmp" / "garage-ui" / "qt"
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
        if dpr != 1:
            dest = dest.parent / f"scale-{round(dpr * 100)}"
        for width, height in (
            SIZES if dpr == 1 else [(round(1366 / dpr), round(768 / dpr))]
        ):
            win.resize(width, height)
            flush()
            for scene in (
                SCENES if width in (1366, 1280, 1440, 1093, 911) else ("home",)
            ):
                if scene == "unplugged" and win.demo:
                    win.leave_demo()
                if scene != "unplugged":
                    win.enter_demo("kalina" if scene == "kalina" else "logan")
                win.change_theme(THEMES[{"day": 1, "night": 2}.get(scene, 0)])
                flush()
                win.scroll.verticalScrollBar().setValue(0)
                flush()
                name = f"{width}x{height}/{scene}"
                path = dest / (name + ".png")
                path.parent.mkdir(exist_ok=True, parents=True)
                shot = win.grab()
                assert shot.devicePixelRatio() == dpr
                assert win.size().toTuple() == (width, height)
                assert win.scroll.horizontalScrollBar().maximum() == 0
                assert shot.save(str(path))
                results[name] = bounds(win)
                print(name, "DPR", dpr, shot.size().toTuple())
                if name == "1366x768/home":
                    win.scroll.verticalScrollBar().setValue(
                        win.scroll.verticalScrollBar().maximum()
                    )
                    flush()
                    assert win.grab().save(str(path.with_name("bottom.png")))
        win.close()
        driver.assert_not_called()
    (dest / "measurements.json").write_text(
        json.dumps({"measurements": results}, indent=1), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
