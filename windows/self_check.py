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
    from garage import __version__, engine_log, usb, PROFILES
    from garage.library import Library, ROOT, DEFAULT_DB
    from garage.inspection import save_vehicle, vehicle
    from garage.workshop import export_csv
    from garage.report_html import save_report
    from garage.virtual_elm import simulate
    from garage.elm_display import render_session
    from garage_qt.design import THEMES
    from garage_qt.main import Window, PAGES
    from garage_qt.simulation import CASES
    from garage_qt.adapter import Waiting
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
    previous = C.QSettings(str(prefs), C.QSettings.IniFormat)
    previous.setValue("theme", "legacy")
    previous.setValue("keep", "yes")
    previous.sync()
    with closing(Library(path)) as db:
        w = Window(db, prefs)
        assert not w.expert
        assert w.active.hero.accessibleName() == "Проверим ваш автомобиль"
        w.set_mode(True)
        assert w.expert and len(PAGES) == 9
        info["views"] = 2
        assert w.windowTitle().startswith(f"Garage Lab {__version__} ")
        w.setAttribute(C.Qt.WA_DontShowOnScreen)
        w.resize(1240, 800)
        w.show()
        assert not w.windowIcon().isNull()
        assert w.page == "home" and not w.demo and w.last is None
        for key in ("home", "diag"):
            w.navigate(key)
            w.active.findChild(W.QAbstractButton, "primary").click()
            assert w.adapter and not w.adapter.selection() and not w.adapter.verified
            info["step"] = "adapter-card"
            w.adapter.card_button.click()
            app.processEvents()
            assert w.sheet and w.sheet.windowTitle() == "Мой адаптер"
            assert not w.sheet.actions["inspectAdapter"].isEnabled()
            assert not w.sheet.items
            w.sheet.reject()
            app.processEvents()
            assert w.adapter.isVisible() and not engine_log.DATABASE.exists()
            assert not engine_log.DATABASE.with_suffix(".adapters.sqlite3").exists()
            info["adapterCard"] = True
            w.adapter.reject()
            assert w.page == key and not w.in_demo and w.selection.sid is None
        info["step"] = "codebook"
        w.active.findChild(W.QAbstractButton, "codebook").click()
        assert C.QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()
        sheet = w.sheet
        assert sheet.book and not sheet.book.warning
        sheet.query.setText("p0700")
        sheet.search()
        app.processEvents()
        shown = " ".join(x.text() for x in sheet.findChildren(W.QLabel))
        assert "Система управления КПП" in shown and "OBDScanner" in shown
        info["reference"] = len(sheet.book.entries)
        assert info["reference"] == 9533
        from garage import passport

        rows, missing = passport.choices()
        assert not missing and len(rows) >= 35160
        assert (
            passport.title({"fields": list(passport.identify(b"XTA219210G0123456"))})
            == "LADA Kalina II"
        )
        assert any(
            f["value"] == "J30A4" for f in passport.identify(b"1HGCM82633A004352")
        )
        info["passport"] = len(rows)
        assert w.selection.sid is None and not engine_log.DATABASE.exists()
        sheet.reject()
        from garage_qt.passport import preview

        preview(w)
        w.sheet.findChild(W.QLineEdit, "vinInput").setText("XTA219210G0123456")
        w.sheet.actions["decodeVIN"].click()
        assert C.QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()
        assert "Kalina" in [x.text() for x in w.sheet.findChildren(W.QLabel)]
        w.sheet.reject()
        assert not engine_log.DATABASE.exists()
        w.navigate("tune")
        assert w.tabs["tune"].text() == "Возможности" and not w.training_config
        info["first_run"] = True
        w.navigate("home")
        for profile in PROFILES:
            w.enter_demo(profile)
            app.processEvents()
            assert w.demo.profile == profile and not w.grab().isNull()
        info["step"] = "diagnosis"
        w.enter_demo("logan")
        w.navigate("diag")
        for tab in ("codes", "values", "systems", "log"):
            w.active.change(tab)
            app.processEvents()
            assert w.active.tab == tab and not w.grab().isNull()
        a, b = w.active.result.blocks
        assert (a.address, b.address) == ("7E8", "7E9")
        assert a.get("010C").value == 1500 and a.get("020C00").value == 2000
        assert a.issues[0].freeze and not a.issues[1].freeze
        w.active.change("values", "7E9")
        assert (
            w.active.block.get("010D").value == 0
            and w.active.block.cause.status == "no_frame"
        )
        info["diagnostic_tabs"] = 4
        info["step"] = "history"
        w.navigate("history")
        app.processEvents()
        assert len(w.active.records) >= 5
        w.active.search.setText("P0301")
        assert w.active.rows.count() >= 3
        w.compare()
        assert "openBefore" in w.sheet.actions
        w.sheet.reject()
        info["history"] = True
        info["step"] = "release"
        from garage_qt.reports import to_pdf
        from garage_qt.systems import units
        from garage_qt.simulation import Endpoint
        from garage.virtual_config import PanelState
        from garage.service import Book, parse
        from PySide6.QtPrintSupport import QPrinter

        assert QPrinter.HighResolution

        def click(key):
            btn = (
                w.sheet.actions[key]
                if w.sheet
                else w.active.findChild(W.QAbstractButton, key)
            )
            assert btn and btn.isEnabled()
            btn.click()
            app.processEvents()

        w.navigate("diag")
        app.processEvents()
        click("analyse")
        review = w.sheet
        review.scene.setCurrentIndex(review.scene.findData("trip"))
        assert "7E9 не ответил" in review.preview.text()
        review.scene.setCurrentIndex(review.scene.findData("warm"))
        assert "Условия отличаются" in review.preview.text()
        to_pdf(tmp / "разбор.pdf", review.html)
        click("close")
        w.navigate("tune")
        app.processEvents()
        click("catalog")
        catalog = w.sheet
        catalog.install.click()
        catalog.commit.click()
        catalog.go.click()
        assert "появилась 1 функция" in catalog.info.text()
        catalog.consent.click()
        catalog.read.click()
        assert "Выключено" in catalog.details.text()
        catalog.tabs.setCurrentIndex(0)
        catalog.remove.click()
        catalog.commit.click()
        assert catalog.active.version == "А"
        click("close")
        info["review"] = info["catalog"] = True
        w.navigate("monitor")
        app.processEvents()
        assert w.active.chart.samples[300] == 1500
        from garage import readiness
        from garage_qt.telemetry import example, channels

        assert readiness.decode(0x82170504).progress == "Завершено 3 из 5"
        assert readiness.decode(0x000B5E4A).progress == "Завершено 2 из 5"
        assert len(channels(example())) == 2
        click("traceExample")
        assert (
            w.sheet
            and w.sheet.findChild(W.QComboBox, "secondChannel").currentData() == 1
        )
        assert any("Пропусков 3" in x.text() for x in w.sheet.findChildren(W.QLabel))
        from garage_qt.dashboard import Panel

        graphs = w.sheet
        graphs.findChild(W.QAbstractButton, "panel").click()
        app.processEvents()
        panel = w.sheet.findChild(Panel)
        assert panel and len(panel.points) == 48 and panel.marks == (17.5,)
        w.sheet.reject()
        app.processEvents()
        assert w.sheet is graphs
        info["dashboard"] = True
        w.sheet.reject()
        info["telemetry"] = True
        from garage_qt.phone import Preview

        phone = Preview(w)
        phone.begin()
        phone.pin.setText(phone.code)
        phone.unlock()
        assert "7E9" in phone.title.text()
        phone.revoke()
        assert not phone.result.text() and not phone.timer.isActive()
        phone.reject()
        app.processEvents()
        info["phone_demo"] = True
        assert w.findChild(W.QAbstractButton, "themeQuick") is None
        click("includeZero")
        assert 0 in w.active.chart.ticks
        click("interval")
        slider = w.active.findChild(W.QSlider, "seek")
        slider.setValue(312)
        click("interval")
        assert w.active.timeline.selection == (300, 312)
        assert "05:00–05:12" in w.active.findChild(W.QLabel, "statistics").text()
        click("interval")
        slider.setValue(300)
        click("mark")
        click("save")
        event = w.active.timeline.clips[0]
        assert (event.start, event.end) == (270, 330)
        w.navigate("care")
        assert (
            sum(j.cents for j in w.lab.book.entries(w.demo.vehicle_id).values())
            == 821000
        )
        w.navigate("reports")
        assert "Для владельца" in w.active.html
        assert f"Garage Lab {__version__}" in w.active.html
        assert "data:image/png;base64," in w.active.html
        click("report:short")
        assert "ДЕМО · УЧЕБНЫЕ ДАННЫЕ" in w.active.html
        assert "P0301" in w.active.html
        assert f"Garage Lab {__version__}" in w.active.html
        assert "data:image/png;base64," in w.active.html
        to_pdf(tmp / "краткое.pdf", w.active.html)
        info["owner62_pdf"] = True
        click("report:shop")
        assert "Обмен с блоком" in w.active.html
        click("incService")
        w.resize(911, 512)
        app.processEvents()
        assert "Замена масла" in w.active.html
        w.resize(1240, 800)
        app.processEvents()
        to_pdf(tmp / "отчёт.pdf", w.active.html)
        w.navigate("diag")
        w.active.change("systems")
        click("extended")
        click("doExtended")
        assert units(w, w.lab.check(w.demo.session))["SRS"]["status"] == "Нет ответа"
        w.navigate("fw")
        assert w.active.findChild(W.QComboBox, "fwSelect")
        w.navigate("diag")
        click("aiLog")
        assert C.QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()
        assert "P0301" in w.sheet.payload.text and w.sheet.copy_all.isEnabled()
        w.sheet.reject()
        app.processEvents()
        info["log_preview"] = True
        w.navigate("tune")
        click("setting:comfort")
        click("preview")
        click("apply")
        assert PanelState(w.config_path, "logan").current["comfort"]
        assert all(Endpoint(method=m).probe() for m in ("usb", "spp", "ble"))
        assert w.grab().devicePixelRatio() == w.devicePixelRatioF()
        info["release"] = True
        w.navigate("home")
        info["step"] = "wizard"
        for case in CASES:
            w.wizard()
            w.sheet.sim.setCurrentIndex(list(CASES).index(case))
            w.sheet.actions["verify"].click()
            assert isinstance(w.sheet, Waiting)
            w.sheet.complete()
            assert w.demo is None
            if case != "absent":
                w.sheet.actions["read"].click()
                w.sheet.complete()
            app.processEvents()
            if case in ("noecu", "absent"):
                assert w.demo is None and w.lab.live is None
                assert "connect" in w.sheet.actions
            else:
                assert w.demo.kind == case and w.active.session_id == w.demo.session
                assert (w.lab.live is None) == (case == "partial")
            if w.sheet:
                w.sheet.reject()
            app.processEvents()
        info["wizard_cases"] = len(CASES)
        w.set_mode(False)
        for scenario, text in (
            ("clean", "В прочитанных группах кодов нет"),
            ("saved", "Обнаружены диагностические коды"),
            ("gap", "Получена часть данных"),
            ("stopped", "Проверка остановлена"),
        ):
            w.example(scenario)
            app.processEvents()
            assert w.active.findChild(W.QLabel, "ownerHeading").text() == text
        info["conclusions62"] = 4
        w.set_mode(True)
        w.leave_demo()
        assert not engine_log.DATABASE.exists()
        for key in PROFILES:
            info["step"] = key
            w.switch(key)
            assert len(w.car.trips()) == 7
            w.navigate("history")
            w.active.example()
            out = w.active.result.toPlainText()
            assert "P0301" in out and "1500" in out and "УЧЕБНЫЕ" in out
            for i in PAGES:
                w.navigate(i)
                app.processEvents()
                assert not w.grab().isNull()
            w.library("reports")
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
            w.library("monitor")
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
        from garage import history

        key = history.save_card(name="Проверка EXE", km=101)
        assert engine_log.migrate() is None
        assert len(list(engine_log.DATABASE.parent.glob("*-before-v2-*.sqlite3"))) == 1
        info["migration"] = True
        Book().save(key, parse("Работа", "2026-12-25", "101", "ТО", "100,99"))
        assert w.theme == THEMES[0] and w.settings.value("keep") == "yes"
        assert w.close()
        w.deleteLater()
        C.QCoreApplication.sendPostedEvents(None, C.QEvent.DeferredDelete)
    with closing(Library(path)) as db:
        assert vehicle("kalina") == {"year": "2012"}
        assert history.catalog()[0][key].km == 101
        assert all(db.car(key).snapshots()[0]["seconds"] == 330 for key in PROFILES)
        assert len(THEMES) == 1 and THEMES[0].name == "Гараж"
    from shutil import copy2
    from sqlite3 import Error

    dst = tmp / "Перенос"
    dst.mkdir()
    for file in (path, engine_log.DATABASE, tmp / "virtual.sqlite3"):
        copy2(file, dst / file.name)
    engine_log.DATABASE = dst / "engine.sqlite3"
    with closing(Library(dst / path.name)) as moved:
        assert moved.car("logan").snapshots()[0]["seconds"] == 330
        assert history.catalog()[0][key].km == 101
        assert next(iter(Book().entries(key).values())).cents == 10099
    assert PanelState(dst / "virtual.sqlite3", "logan").current["comfort"]
    info["moved"] = True
    bad = tmp / "занято"
    bad.write_text("test", encoding="utf-8")
    try:
        Library(bad / "garage.sqlite3")
    except (OSError, Error):
        assert bad.read_text(encoding="utf-8") == "test"
        info["unavailable"] = True
    else:
        raise AssertionError("Ожидался отказ доступа")
    assert "garage_usb" not in sys.modules and "serial" not in sys.modules
    info.update(
        garage_version=__version__,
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
