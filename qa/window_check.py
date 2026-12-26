"""Проверка оконного запуска в отдельной копии на Windows без подключения к USB."""

import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch


def _probe():
    home = Path(__file__).resolve().parent
    assert sys.stdout is None and sys.stderr is None
    sys.path.insert(0, str(home))
    from garage import __version__, library, desktop

    local = (
        home.parents[1]
        / ".qt-runtime"
        / f"py{sys.version_info.major}{sys.version_info.minor}"
    )
    if local.is_dir():
        sys.path.insert(0, str(local))

    assert library.ROOT == home
    assert not (home / "data").exists()
    seen = []

    def inspect(root):
        root.update()
        assert root.winfo_viewable()
        assert "Garage Lab " + __version__ in root.title()
        current = root.report_callback_exception.__self__
        assert isinstance(current, app.GarageApp)
        for key in ("logan", "kalina"):
            current.switch(key)
            root.update()
            page = current.inspections
            assert key == page.profile
            page.example()
            root.update()
            result = page.result.get("1.0", "end")
            assert "1500" in result and "P0301" in result and "УЧЕБНЫЕ" in result
            assert page.selected is None
            seen.append(key)
        current.close()

    if desktop.load_runtime():
        from PySide6.QtWidgets import QApplication
        from garage_qt.main import Window

        def verify_qt():
            QApplication.processEvents()
            current = next(
                x for x in QApplication.topLevelWidgets() if isinstance(x, Window)
            )
            assert current.isVisible() and current.page == "home"
            assert not current.in_demo
            current.navigate("history")
            assert "Garage Lab " + __version__ in current.windowTitle()
            for key in ("logan", "kalina"):
                current.switch(key)
                page = current.active
                assert page.key == key
                page.example()
                QApplication.processEvents()
                result = page.result.toPlainText()
                assert "1500" in result and "P0301" in result and "УЧЕБНЫЕ" in result
                assert page.selected is None
                seen.append(key)
            assert current.close()
            return 0

        gui = "PySide6"
        loop = patch.object(QApplication, "exec", staticmethod(verify_qt))
    else:
        import tkinter as tk
        from garage import app

        gui = "Tkinter"
        loop = patch.object(tk.Tk, "mainloop", inspect)
    with (
        patch(
            "garage.usb.import_module", side_effect=AssertionError("USB запрещён")
        ) as driver,
        loop,
    ):
        try:
            runpy.run_path(str(home / "Garage.pyw"), run_name="__main__")
        except SystemExit as exc:
            assert exc.code == 0
        assert seen == ["logan", "kalina"]
        driver.assert_not_called()
    assert (home / "data" / "garage.sqlite3").is_file()
    assert not (home / "data" / "engine.sqlite3").exists()
    return f"Python {sys.version.split()[0]} · {gui} · окно открыто, консоли нет, примеры Logan и Kalina показаны, USB не загружен."


def run(association):
    if sys.platform != "win32":
        raise RuntimeError("Эта проверка предназначена для Windows.")
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp) / "Программа Garage Lab"
        folder.mkdir()
        for part in (
            "garage",
            "garage_qt",
            "garage-plan/assets",
            "config-examples",
            "examples",
        ):
            shutil.copytree(
                root / part, folder / part, ignore=shutil.ignore_patterns("__pycache__")
            )
        for file in ("Garage.pyw", "Garage Lab.pyw", "garage_usb.py"):
            shutil.copyfile(root / file, folder / file)
        (folder / "qa").mkdir()
        for file in ("obd-sample.json", "obd-kalina.json"):
            shutil.copyfile(root / "qa" / file, folder / "qa" / file)
        probe = folder / "probe.pyw"
        shutil.copyfile(__file__, probe)
        result = folder / "result.txt"
        if association:
            # Пускатель Windows может удерживать текущую папку после выхода Tk.
            os.startfile(str(probe), cwd=root)
        else:
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            subprocess.run([pythonw, "-B", probe], check=True, cwd=tmp, timeout=25)
        deadline = time.monotonic() + 25
        while not result.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        message = result.read_text(encoding="utf-8")
        if not message.startswith("Python "):
            raise RuntimeError(message)
        print(message)


if __name__ == "__main__":
    if Path(__file__).suffix == ".pyw":
        try:
            result = _probe()
        except BaseException:
            import traceback

            result = traceback.format_exc()
        out = Path(__file__).with_name("result.txt")
        pending = out.with_suffix(".tmp")
        pending.write_text(result, encoding="utf-8")
        pending.replace(out)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        run("--association" in sys.argv)
