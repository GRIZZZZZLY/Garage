"""Запуск чистой копии Garage без pip, сторонних пакетов и данных владельца."""

import os
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        base = Path(folder)
        env = base / "venv"
        app = base / "Garage"
        venv.EnvBuilder(with_pip=False, system_site_packages=False).create(env)
        python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        app.mkdir()
        shutil.copyfile(ROOT / "garage_usb.py", app / "garage_usb.py")
        for name in ("Garage.pyw", "Garage Lab.pyw"):
            shutil.copyfile(ROOT / name, app / name)
        (app / "qa").mkdir()
        shutil.copyfile(ROOT / "qa/obd-sample.json", app / "qa/obd-sample.json")
        shutil.copyfile(ROOT / "qa/obd-kalina.json", app / "qa/obd-kalina.json")
        for part, pattern in (
            ("garage", "*.py"),
            ("garage_qt", "*.py"),
            ("examples", "*.json"),
            ("config-examples", "*.json"),
            ("tests", "test_*.py"),
        ):
            target = app / part
            target.mkdir(parents=True)
            for source in (ROOT / part).glob(pattern):
                shutil.copyfile(source, target / source.name)

        shutil.copyfile(ROOT / "garage/brand.png", app / "garage/brand.png")
        shutil.copytree(ROOT / "garage/reference", app / "garage/reference")

        def run(*args):
            subprocess.run([python, "-E", "-s", "-B", *args], cwd=app, check=True)

        run("-c", "import importlib.metadata as m; assert not list(m.distributions())")
        run("-m", "garage", "check")
        if (app / "data").exists():
            raise RuntimeError("При проверке ПК создана папка пользовательских данных.")
        run("-m", "unittest", "discover", "-s", "tests")
        print("Проверка чистой копии Garage без сторонних пакетов пройдена.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
