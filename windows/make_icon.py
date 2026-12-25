"""Векторный знак Garage и значок Windows с отдельным рисунком для малых размеров."""

import struct
from pathlib import Path
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

HERE = Path(__file__).resolve().parent
SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
SMALL = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
<rect x="0" y="0" width="32" height="32" rx="7" fill="#1a2028"/>
<path d="M4 24V11L16 4 28 11V24" stroke="#ffbf48" stroke-width="3" stroke-linejoin="round" stroke-linecap="round" fill="none"/>
<path d="M7 25V18L9 16 11 12H21L23 16 25 18V25H21V23H11V25Z" fill="#ffb431"/>
<path d="M12 16L13 14H19L20 16Z M7 19H25V22H7Z" fill="#1a2028"/>
<path d="M8 19H12V21H8Z M20 19H24V21H20Z" fill="#fff"/>
</svg>"""


def render(size):
    src = SMALL if size <= 32 else (HERE / "Garage.svg").read_bytes()
    renderer = QSvgRenderer(src)
    if not renderer.isValid():
        raise ValueError("Повреждён исходный рисунок")
    image = QImage(size * 4, size * 4, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    image = image.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    if not image.save(buf, "PNG"):
        raise OSError("Не удалось подготовить значок")
    return bytes(data)


def make():
    header = struct.pack("<HHH", 0, 1, len(SIZES))
    images = b""
    for size in SIZES:
        png = render(size)
        header += struct.pack(
            "<BBBBHHII",
            size % 256,
            size % 256,
            0,
            0,
            1,
            32,
            len(png),
            6 + 16 * len(SIZES) + len(images),
        )
        images += png
    target = HERE.parent / "garage_qt" / "Garage.ico"
    target.write_bytes(header + images)
    print(target.name, len(header + images), SIZES)


if __name__ == "__main__":
    make()
