"""Запуск проверок Garage в отдельном процессе без доступа к устройствам и рабочим БД."""

import os
import runpy
import sys
from pathlib import Path
from urllib.request import url2pathname

ROOT = Path(__file__).resolve().parents[1]


def forbidden(*args, **kwargs):
    raise AssertionError("В проверках Garage доступ к устройствам и сети запрещён")


def audit(event, args):
    if event in {
        "socket.connect",
        "socket.sendto",
        "socket.getaddrinfo",
        "socket.bind",
    }:
        # На Windows asyncio создаёт внутреннюю пару сокетов для Playwright.
        # Разрешён только вызов из реализации socketpair в стандартной библиотеке.
        if sys.platform == "win32" and event in {"socket.connect", "socket.bind"}:
            import socket

            if sys._getframe(1).f_code is getattr(
                socket.socketpair, "__code__", None
            ) and args[1][0] in ("127.0.0.1", "::1"):
                return
        forbidden()
    if event == "sqlite3.connect":
        name = os.fsdecode(args[0])
        if name == ":memory:":
            return
        for filename in ("garage-reference.sqlite3", "vpic.sqlite3"):
            reference = ROOT / "garage/reference" / filename
            if (
                name == reference.as_uri() + "?mode=ro&immutable=1"
                and reference.resolve() == reference
            ):
                return
        if name.startswith("file:"):
            name = url2pathname(name[5:].split("?", 1)[0])
        path = Path(name).resolve()
        if not path.is_relative_to(ROOT) or not path.relative_to(ROOT).parts[
            0
        ].startswith("tmp"):
            raise AssertionError("SQLite разрешён только во временной папке теста")


def install():
    if getattr(sys, "_garage_offline", False):
        return
    sys.addaudithook(audit)
    try:
        import serial
        from serial.tools import list_ports
    except ModuleNotFoundError as exc:
        if exc.name != "serial":
            raise
    else:
        serial.Serial.open = forbidden
        list_ports.comports = forbidden
        serial.serial_for_url = forbidden
    sys._garage_offline = True


if __name__ == "__main__":
    sys.modules["qa.offline"] = sys.modules[__name__]
    install()
    # Дочерние вызовы CLI из unittest получают те же ограничения.
    os.environ["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "qa" / "isolated"), str(ROOT), os.getenv("PYTHONPATH", "")]
    )
    sys.argv.pop(0)
    runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
