"""Проверка 0.9 с pySerial и подменой всех устройств. Журнал и отчёт временные."""

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import serial
from serial.tools import list_ports
from serial.tools.list_ports_common import ListPortInfo

from garage.engine import read_basic
from garage.library import ROOT
from garage.usb_report import export_last, replay


def run():
    print(
        f"Python {sys.version.split()[0]} · pySerial {serial.__version__} · УЧЕБНЫЕ ДАННЫЕ"
    )
    doc = json.loads((ROOT / "qa/obd-sample.json").read_text(encoding="utf-8"))
    port = ListPortInfo("COM12", skip_link_detection=True)
    port.vid, port.pid = 14, 25
    device = Mock(is_open=False)
    device.open.side_effect = lambda: setattr(device, "is_open", True)
    device.close.side_effect = lambda: setattr(device, "is_open", False)
    commands = "ATI ATD ATM0 ATS1 ATH1 ATCAF1 ATSP0 0100 ATDPN 010C 0105 010D 03 07 0A 020000 020200 020C00 020500 020D00 ATPC".split()
    responses = {"ATI": "ELM327 v1.5", "ATDPN": "A6", "0100": "\r".join(doc["support"])}
    responses.update(
        {entry["request"]: "\r".join(entry["reply"]) for entry in doc["responses"]}
    )
    pending = bytearray()
    sent = []

    def write(data):
        assert not pending and data == commands[len(sent)].encode() + b"\r"
        command = data[:-1].decode()
        sent.append(command)
        pending.extend(data + responses.get(command, "OK").encode() + b"\r>")
        return len(data)

    def read(size):
        length = min(size, 5)
        part = bytes(pending[:length])
        del pending[:length]
        return part

    device.write.side_effect = write
    device.read.side_effect = read
    with (
        tempfile.TemporaryDirectory(dir=ROOT) as folder,
        patch("garage.engine_log.DATABASE", Path(folder) / "stand.sqlite3"),
        patch.object(
            serial.Serial, "open", side_effect=AssertionError("Открытие запрещено")
        ) as opening,
        patch.object(list_ports, "comports", return_value=[port]) as ports,
        patch.object(serial, "Serial", return_value=device),
    ):
        result = read_basic(
            "COM12",
            38400,
            "logan",
            confirmed=True,
            vehicle_confirmed=True,
            basic_confirmed=True,
        )
        assert sent == commands
        device.close.assert_called_once()
        print("Запросы к модели · " + " → ".join(sent))
        export_last("logan", Path(folder))
        (saved,) = Path(folder).glob("Garage-logan-*/record.json")
        text = replay(saved)
        html = saved.with_name("report.html").read_text(encoding="utf-8")
        for value in (
            "1500 об/мин",
            "76 °C",
            "P0301",
            "P0133",
            "2000 об/мин",
            "90 °C",
            "45 км/ч",
            "Ответ 7E9",
        ):
            assert all(value in output for output in (result, text, html))
        assert text.split("Протокол — ")[1] == result.split("Протокол — ")[1]
        assert "COM12" not in html + saved.read_text(encoding="utf-8")
        ports.assert_called_once()
        opening.assert_not_called()
        print(
            "Два блока, три группы кодов, стоп-кадр, HTML и повторный разбор JSON проверены."
        )
        print("Один сеанс модели. Реальных открытий нет.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run()
