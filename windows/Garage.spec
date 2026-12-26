# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys

from PyInstaller.config import CONF
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH).parent
sys.path.insert(0, str(root))
from garage import APP_NAME
from windows.resources import ICO, assets, notices, version_info

data = list(assets()) + copy_metadata("pyserial")
data.append((str(notices(Path(CONF["workpath"]))), "."))
a = Analysis(
    [str(root / "windows" / "launcher.py")],
    pathex=[str(root)],
    binaries=[],
    datas=data,
    hiddenimports=[
        "garage_usb",
        "serial.tools.list_ports_windows",
        "PySide6.QtOpenGL",
        "PySide6.QtOpenGLWidgets",
    ],
    excludes=[
        "tkinter",
        "_tkinter",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtTest",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtDesigner",
        "PyQt5",
        "PyQt6",
        "PySide2",
        "matplotlib",
        "scipy",
        "IPython",
        "numpy.tests",
        "serial.tools.list_ports_osx",
        "serial.tools.list_ports_posix",
        "serial.serialposix",
        "serial.serialjava",
        "serial.serialcli",
        "PySide6.QtNetwork",
    ],
    optimize=0,
)
# Интерфейс на русском языке. Оставляем русский перевод системных диалогов Qt.
a.datas = [
    item
    for item in a.datas
    if not item[0].endswith(".qm") or item[0].endswith("_ru.qm")
]
# Графики рисуются QPainter. QtOpenGL импортируется PyQtGraph, но программный
# эмулятор OpenGL и модули для печати в других ОС здесь не используются.
plugins = {
    "qwindows.dll",
    "qmodernwindowsstyle.dll",
    "qico.dll",
    "qsvg.dll",
    "qsvgicon.dll",
}
a.binaries = [
    item
    for item in a.binaries
    if Path(item[0]).name.lower() != "opengl32sw.dll"
    and ("plugins" not in Path(item[0]).parts or Path(item[0]).name.lower() in plugins)
]
for name, path, _ in a.binaries:
    if not any(
        Path(path).resolve().is_relative_to(Path(base).resolve())
        for base in (sys.prefix, sys.base_prefix)
    ):
        raise ValueError(f"Библиотека вне окружения сборки: {name}")
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=APP_NAME,
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ICO),
    version=version_info(),
)
