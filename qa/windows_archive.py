"""Проверка содержимого Garage Lab.exe без запуска и без обращения к USB."""

import hashlib
from pathlib import Path
import struct
import sys

import pefile
from PyInstaller.archive.readers import CArchiveReader
from garage import __version__
from windows.resources import ICO, assets
from windows.make_icon import SIZES


def check(path):
    with pefile.PE(str(path)) as pe:
        assert pe.FILE_HEADER.Machine == 0x8664
        assert pe.OPTIONAL_HEADER.Subsystem == 2
        resources = {
            x.id: x.directory.entries for x in pe.DIRECTORY_ENTRY_RESOURCE.entries
        }
        assert set(resources) >= {3, 14, 16, 24}
        images = []
        for entry in resources[3]:
            item = entry.directory.entries[0].data.struct
            images.append(pe.get_data(item.OffsetToData, item.Size))
        ico = ICO.read_bytes()
        assert len(images) == len(SIZES) == struct.unpack_from("<H", ico, 4)[0]
        for i, size in enumerate(SIZES):
            width, height, _, _, _, depth, length, offset = struct.unpack_from(
                "<BBBBHHII", ico, 6 + i * 16
            )
            assert width == height == size % 256 and depth == 32
            assert ico[offset : offset + length] in images
    print("PE x64 GUI, иконки", *SIZES)

    archive = CArchiveReader(str(path))
    names = {name.replace(chr(92), "/"): name for name in archive.toc}
    for file, target in assets():
        key = (Path(target) / Path(file).name).as_posix()
        assert archive.extract(names[key]) == Path(file).read_bytes(), key
    from garage.passport import DIGESTS

    for filename, digest in DIGESTS.items():
        assert (
            hashlib.sha256(
                archive.extract(names["garage/reference/" + filename])
            ).hexdigest()
            == digest
        )
    for name in names:
        if name == "garage/reference/vpic.sqlite3":
            continue
        parts = Path(name.lower()).parts
        assert not set(parts) & {
            "data",
            "tmp",
            ".qt-runtime",
            ".win-build",
            "tests",
            "garage-next",
            "garage-3.1",
            "garage-3.4",
            "__pycache__",
        }
        if name == "garage/reference/garage-reference.sqlite3":
            from garage.codes import SHA256

            assert hashlib.sha256(archive.extract(names[name])).hexdigest() == SHA256
            continue
        assert not name.lower().endswith(
            (".sqlite3", ".db", ".ini", ".env", ".pem", ".key")
        )
    assert {
        "NOTICE.txt",
        "garage/reference/garage-reference.sqlite3",
        "garage/reference/sources.lock.json",
        "PySide6/plugins/platforms/qwindows.dll",
        "PySide6/plugins/imageformats/qico.dll",
        "PySide6/translations/qtbase_ru.qm",
        "python313.dll",
        "sqlite3.dll",
        "pyserial-3.5.dist-info/METADATA",
    } <= names.keys()
    assert "ucrtbase.dll" not in names and not any(
        name.startswith("api-ms-win-") for name in names
    )
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    assert "garage_qt.advice" not in modules
    assert {
        "garage.branding",
        "garage_qt.owner",
        "garage.diagnostic_log",
        "garage_qt.log_preview",
        "garage_qt.dashboard",
        "garage.experience",
        "garage_qt.experience",
        "garage_qt.phone",
    } <= modules.keys()
    assert not any("garage-4.6/" in name or "CASES.json" in name for name in names)
    assert not any(Path(n).stem.startswith(("sedan", "hatch")) for n in names)
    from windows.resources import TERMS, REFERENCE

    notice = archive.extract(names["NOTICE.txt"]).decode("utf-8").replace("\r\n", "\n")
    assert (
        notice.startswith(f"Garage Lab {__version__} для Windows x64")
        and "{garage_version}" not in notice
    )
    for _, name in TERMS:
        assert (REFERENCE / "notices" / name).read_text(encoding="utf-8") in notice
    print("Сверены база кодов, список источников и четыре уведомления.")
    assert "The Inter Project Authors" in archive.extract(names["NOTICE.txt"]).decode(
        "utf-8"
    )
    assert not any(
        n.startswith("garage-plan/") and not n.startswith("garage-plan/assets/")
        for n in names
    )
    assert {
        "garage_usb",
        "garage.engine",
        "garage.adapter_check",
        "garage.adapter_store",
        "garage.adapter_report",
        "garage.conclusion",
        "garage_qt.adapter_card",
        "garage.capabilities",
        "garage.codes",
        "garage.passport",
        "garage.series",
        "garage.review",
        "garage.catalog",
        "garage_qt.catalog",
        "garage.review_store",
        "garage_qt.review",
        "garage.readiness",
        "garage_qt.telemetry",
        "garage_qt.passport",
        "garage_qt.codebook",
        "garage_qt.first",
        "garage.engine_log",
        "garage_qt.main",
        "garage_qt.overview",
        "garage_qt.vehicle",
        "garage_qt.adapter",
        "garage_qt.simulation",
        "garage_qt.dialogs",
        "garage_qt.preferences",
        "garage_qt.plots",
        "garage.virtual_elm",
        "garage.report_html",
        "serial.serialwin32",
        "serial.tools.list_ports_windows",
    } <= modules.keys()
    print("Совпали 14 поездок, 4 настройки, 2 примера OBD-II, лицензия и значок.")
    print(
        "Сверены Inter и OFL, палитры, иконки, новый адаптер и логотип и модуль контуров машин."
    )
    print("Встроенные модули Windows и pySerial есть, личных баз и настроек нет.")
    print(path.name, path.stat().st_size, "байт")
    print("SHA-256", hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    check(Path(sys.argv[1]))
