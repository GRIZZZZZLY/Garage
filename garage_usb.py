"""Необязательный модуль для USB ELM327. Загрузка сама по себе не ищет порты."""

import serial
from serial.tools import list_ports

if getattr(serial, "__version__", None) != "3.5" or not hasattr(serial, "Serial"):
    raise ImportError("Для USB требуется pySerial 3.5")


def ports():
    return list_ports.comports(include_links=False)


def device(baud):
    # Передача имени в конструктор pySerial сразу открыла бы устройство.
    return serial.Serial(
        port=None,
        baudrate=baud,
        bytesize=8,
        parity="N",
        stopbits=1,
        timeout=0.1,
        write_timeout=0.75,
        xonxoff=False,
        rtscts=False,
        dsrdtr=False,
    )
