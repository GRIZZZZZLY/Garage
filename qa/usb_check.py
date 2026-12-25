"""Проверка с установленным pySerial 3.5. Системный список и открытие подменены."""

import sys
from unittest.mock import Mock, patch

import serial
from serial.tools import list_ports
from serial.tools.list_ports_common import ListPortInfo

from garage.__main__ import main


def run():
    candidate = ListPortInfo("COM12", skip_link_detection=True)
    candidate.vid, candidate.pid = 0x1234, 0x5678
    print(
        f"Python {sys.version.split()[0]} · pySerial {serial.__version__} · модель в памяти"
    )
    # Сначала запрещаем реальное открытие и системное перечисление. Даже при
    # ошибке в конструкторе до вызовов ОС дело не дойдёт.
    with (
        patch.object(
            serial.Serial, "open", side_effect=AssertionError("Открытие запрещено")
        ) as opening,
        patch.object(list_ports, "comports", return_value=[candidate]) as ports,
    ):
        import garage_usb

        with_device = garage_usb.device(38400)
        assert not with_device.is_open and with_device.port is None
        assert with_device.baudrate == 38400
        assert (with_device.bytesize, with_device.parity, with_device.stopbits) == (
            8,
            "N",
            1,
        )
        assert with_device.timeout == 0.1 and with_device.write_timeout == 0.75
        assert not (with_device.rtscts or with_device.dsrdtr or with_device.xonxoff)
        opening.assert_not_called()
        ports.assert_not_called()

        device = Mock(is_open=False)
        device.open.side_effect = lambda: setattr(device, "is_open", True)
        device.close.side_effect = lambda: setattr(device, "is_open", False)
        device.write.return_value = 4
        device.read.side_effect = [b"ATI\r\r\nELM", b"327 v1.5\r", b">"]
        with patch.object(serial, "Serial", return_value=device) as constructor:
            assert main(["usb", "list"]) == 0
            constructor.assert_not_called()
            assert (
                main(
                    ["usb", "check", "--port", "COM12", "--baud", "38400", "--confirm"]
                )
                == 0
            )
            assert (
                constructor.call_count == 1
                and constructor.call_args.kwargs["port"] is None
            )
            assert ports.call_count == 2 and device.port == "COM12"
            device.open.assert_called_once()
            device.write.assert_called_once_with(b"ATI\r")
            device.close.assert_called_once()
            opening.assert_not_called()
            print(
                "Модель · одно открытие, один ATI, одно закрытие. Реальных открытий нет."
            )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run()
