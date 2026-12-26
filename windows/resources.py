"""Явный состав ресурсов Garage Lab.exe, свойства файла и уведомления о лицензиях."""

from importlib.metadata import distribution
from pathlib import Path
import sys

from garage import APP_NAME, __version__
from garage.inspection_text import SAMPLES
from garage.source import SCENARIOS
from garage import PROFILES

ROOT = Path(__file__).resolve().parents[1]
ICO = ROOT / "garage_qt" / "Garage.ico"
ART = ROOT / "garage-plan" / "assets"


REFERENCE = ROOT / "garage" / "reference"
TERMS = (
    (
        "gor3a · vehicle-makes-models · autoevolution.com · ODbL 1.0",
        "vehicles-ODbL.txt",
    ),
    ("Pavel Arkhipov · OBDScanner · MIT", "OBDScanner-LICENSE.txt"),
    ("OBDex · CC0 1.0", "OBDex-LICENSE-DATA.txt"),
    ("opencars · vin-decoder-api · MIT", "vin-decoder-api-LICENSE.txt"),
)


def assets():
    files = [
        ICO,
        ROOT / "LICENSE",
        REFERENCE / "garage-reference.sqlite3",
        REFERENCE / "sources.lock.json",
        REFERENCE / "vpic.sqlite3",
        REFERENCE / "makes-models.csv",
        REFERENCE / "engines.csv",
        REFERENCE / "model-catalog.json",
    ]
    files += [ART / "tokens.json", ART / "icons.json"]
    files += [
        ART / "fonts" / name for name in ("Inter-400.ttf", "Inter-700.ttf", "OFL.txt")
    ]
    files += [ROOT / "garage_qt" / "adapter-lab.png", ROOT / "garage" / "brand.png"]
    for key in PROFILES:
        files += [ROOT / "examples" / f"{key}-{scene}.json" for scene in SCENARIOS]
        files += [
            ROOT / "config-examples" / f"{key}-{name}.json"
            for name in ("initial", "enabled")
        ]
        files.append(ROOT / "qa" / SAMPLES[key])
    for file in files:
        if (
            not file.is_file()
            or file.is_symlink()
            or not file.resolve().is_relative_to(ROOT)
        ):
            raise ValueError(f"Недоступен ресурс {file.name}")
        yield str(file), str(file.parent.relative_to(ROOT))


def package_text(name, filename):
    dist = distribution(name)
    entry = next(
        f for f in dist.files if ".dist-info/" in str(f) and f.name == filename
    )
    return dist.locate_file(entry)


def notices(folder):
    folder.mkdir(exist_ok=True, parents=True)
    file = folder / "NOTICE.txt"
    terms = ROOT / "windows" / "licenses"
    parts = [
        (APP_NAME, ROOT / "LICENSE"),
        *((title, REFERENCE / "notices" / name) for title, name in TERMS),
        ("Inter (SIL Open Font License 1.1)", ART / "fonts" / "OFL.txt"),
        ("CPython", Path(sys.base_prefix) / "LICENSE.txt"),
        ("PyQtGraph", package_text("pyqtgraph", "LICENSE.txt")),
        ("NumPy", package_text("numpy", "LICENSE.txt")),
        ("colorama", package_text("colorama", "LICENSE.txt")),
        ("pySerial", terms / "pySerial-3.5.txt"),
        ("OpenSSL (Apache License 2.0)", terms / "OpenSSL.txt"),
        ("Expat", terms / "Expat.txt"),
        ("zlib", terms / "zlib.txt"),
        ("Qt, PySide6, shiboken6 — GNU LGPL v3", terms / "LGPL-3.0.txt"),
        ("GNU GPL v3", terms / "GPL-3.0.txt"),
        ("Загрузчик PyInstaller", package_text("pyinstaller", "COPYING.txt")),
    ]
    text = (
        (ROOT / "windows" / "components.txt")
        .read_text(encoding="utf-8")
        .replace("{garage_version}", __version__)
    )
    for title, path in parts:
        text += (
            "\n\n" + title + "\n" + "─" * 56 + "\n" + path.read_text(encoding="utf-8")
        )
    file.write_text(text, encoding="utf-8")
    return file


def version_info():
    from PyInstaller.utils.win32 import versioninfo as v

    version = tuple(map(int, __version__.split("."))) + (0, 0)
    strings = {
        "CompanyName": APP_NAME,
        "FileDescription": "Garage Lab — диагностика и обслуживание",
        "FileVersion": ".".join(map(str, version)),
        "InternalName": APP_NAME,
        "LegalCopyright": "Garage contributors · MIT",
        "OriginalFilename": f"{APP_NAME}.exe",
        "ProductName": APP_NAME,
        "ProductVersion": __version__,
    }
    return v.VSVersionInfo(
        ffi=v.FixedFileInfo(
            filevers=version, prodvers=version, flags=0, OS=0x40004, fileType=1
        ),
        kids=[
            v.StringFileInfo(
                [
                    v.StringTable(
                        "041904B0",
                        [v.StringStruct(k, val) for k, val in strings.items()],
                    )
                ]
            ),
            v.VarFileInfo([v.VarStruct("Translation", [1049, 1200])]),
        ],
    )
