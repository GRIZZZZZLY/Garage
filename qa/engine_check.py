"""Проверка с pySerial и двумя вымышленными блоками. Вся передача остаётся в памяти."""

import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import serial
from serial.tools import list_ports
from serial.tools.list_ports_common import ListPortInfo

from garage.__main__ import main
from garage.library import ROOT


def run():
    candidate = ListPortInfo("COM12", skip_link_detection=True)
    candidate.vid, candidate.pid = 0x1234, 0x5678
    print(
        f"Python {sys.version.split()[0]} · pySerial {serial.__version__} · УЧЕБНЫЙ СТЕНД"
    )
    device = Mock(is_open=False)
    device.open.side_effect = lambda: setattr(device, "is_open", True)
    device.close.side_effect = lambda: setattr(device, "is_open", False)
    responses = {
        "ATI": "ELM327 v1.5",
        "0100": "SEARCHING...\r7E8 06 41 00 08 18 00 01 00\r7E9 06 41 00 00 08 00 00 00",
        "ATDPN": "A6",
        "0120": "7E8 06 41 20 80 00 00 00 00",
    }
    sent = []

    def write(data):
        command = data[:-1].decode("ascii")
        sent.append(command)
        device.read.return_value = (
            data + responses.get(command, "OK").encode("ascii") + b"\r>"
        )
        return len(data)

    device.write.side_effect = write

    with (
        tempfile.TemporaryDirectory(dir=ROOT) as folder,
        patch("garage.engine_log.DATABASE", Path(folder) / "stand.sqlite3"),
        patch.object(
            serial.Serial, "open", side_effect=AssertionError("Открытие запрещено")
        ) as opening,
        patch.object(list_ports, "comports", return_value=[candidate]),
        patch.object(serial, "Serial", return_value=device),
    ):
        result = main(
            [
                "usb",
                "supported",
                "--port",
                "COM12",
                "--baud",
                "38400",
                "--profile",
                "logan",
                "--confirm",
                "--confirm-vehicle",
            ]
        )
        assert result == 0
        assert sent == [
            "ATI",
            "ATD",
            "ATM0",
            "ATS1",
            "ATH1",
            "ATCAF1",
            "ATSP0",
            "0100",
            "ATDPN",
            "0120",
            "ATPC",
        ]
        print("Запросы к модели · " + " → ".join(sent))
        device.close.assert_called_once()
        opening.assert_not_called()
        print("Два учебных ответа разделены. Реальных открытий нет.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run()
