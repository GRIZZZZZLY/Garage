"""Самопроверка собранной программы с временным хранилищем без доступа к устройствам."""

import json
import sys
from pathlib import Path
from contextlib import closing
from tempfile import TemporaryDirectory
from importlib.metadata import version
from importlib.util import find_spec


def _exercise(tmp, info):
    from PySide6 import QtCore as C, QtWidgets as W
    from garage import engine_log, usb, PROFILES
    from garage.library import Library, ROOT, DEFAULT_DB
    from garage.inspection import save_vehicle, vehicle
    from garage.workshop import export_csv
    from garage.report_html import save_report
    from garage.virtual_elm import simulate
    from garage.elm_display import render_session
    from garage_qt.design import THEMES
    from garage_qt.main import Window, PAGES
    from garage_qt.preflight import summary

    def blocked(*args):
        raise AssertionError("USB запрещён")

    usb.import_module = blocked
    info["step"] = "paths"
    data = Path(sys.executable).resolve().parent / "data"
    assert DEFAULT_DB == data / "garage.sqlite3"
    assert engine_log.DATABASE == data / "engine.sqlite3"
    assert (ROOT / "NOTICE.txt").is_file()
    engine_log.DATABASE = tmp / "engine.sqlite3"
    assert find_spec("garage_usb") is not None and find_spec("serial") is not None
    assert version("pyserial") == "3.5"
    app = W.QApplication([])
    app.setStyle("Fusion")
    info["step"] = "examples"
    info["preflight"] = summary()
    assert "поездок 14, копий настроек 4" in info["preflight"]
    assert "Примеры Logan и Kalina проверены" in info["preflight"]
    path = tmp / "garage.sqlite3"
    prefs = tmp / "display.ini"
    with closing(Library(path)) as db:
        w = Window(db, prefs)
        w.setAttribute(C.Qt.WA_DontShowOnScreen)
        w.resize(1240, 800)
        w.show()
        assert not w.windowIcon().isNull()
        for key in PROFILES:
            info["step"] = key
            w.switch(key)
            assert len(w.car.trips()) == 7
            w.navigate(0)
            w.active.example()
            out = w.active.result.toPlainText()
            assert "P0301" in out and "1500" in out and "УЧЕБНЫЕ" in out
            for i in range(len(PAGES)):
                w.navigate(i)
                app.processEvents()
                assert not w.grab().isNull()
            w.active.selectors[1][0].setCurrentIndex(2)
            w.active.select(1)
            for kind in ("owner", "service"):
                report = tmp / f"{key}-{kind}.html"
                save_report(w.active.report, kind, report)
                assert "P0301" in report.read_text(encoding="utf-8")
            assert "010C" in render_session(simulate(w.trip.record, 300), trace=True)
            w.open_usb()
            app.processEvents()
            assert (
                w.adapter.port.currentIndex() == -1 and not w.adapter.basic.isEnabled()
            )
            w.adapter.reject()
            w.navigate(2)
            for theme in THEMES:
                w.change_theme(theme)
                app.processEvents()
                w.active.seek(300)
                assert w.active.current.text() == "1 500 об/мин"
                assert not w.active.chart.grab().isNull()
            w.active.seek(330)
            w.active.snapshot()
            export_csv(tmp / (key + ".csv"), w.trip.record)
        info["step"] = "storage"
        save_vehicle("kalina", {"year": "2012"})
        assert not vehicle("logan")
        assert w.close()
        w.deleteLater()
        C.QCoreApplication.sendPostedEvents(None, C.QEvent.DeferredDelete)
    with closing(Library(path)) as db:
        assert vehicle("kalina") == {"year": "2012"}
        assert all(db.car(key).snapshots()[0]["seconds"] == 330 for key in PROFILES)
        assert (
            C.QSettings(str(prefs), C.QSettings.IniFormat).value("theme")
            == THEMES[-1].name
        )
    assert "garage_usb" not in sys.modules and "serial" not in sys.modules
    info.update(
        profiles=list(PROFILES),
        pages=len(PAGES),
        themes=len(THEMES),
        reports=4,
        virtual_elm=True,
        storage=True,
        usb_loaded=False,
    )


def check():
    info = {"step": "imports", "ok": False}
    failed = []
    sys.excepthook = lambda kind, exc, tb: failed.append(kind.__name__)
    try:
        with TemporaryDirectory(prefix="Garage-check-") as folder:
            _exercise(Path(folder), info)
        if failed:
            raise RuntimeError(failed[0])
        info.update(step="complete", ok=True)
    except Exception as exc:
        info["error"] = type(exc).__name__
    try:
        with Path("Garage-check.json").open("x", encoding="utf-8") as file:
            json.dump(info, file, ensure_ascii=False, indent=2)
    except OSError:
        return 2
    return 0 if info["ok"] else 1
