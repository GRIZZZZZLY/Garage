"""Векторный знак Garage Lab и значок Windows с отдельным рисунком для малых размеров."""

import struct
from pathlib import Path
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

HERE = Path(__file__).resolve().parent
SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
SMALL = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
<rect width="32" height="32" rx="7" fill="#171c24"/>
<path d="M3 23V17L6 14 9 9Q16 8 23 9L26 14 29 17V23M4 14H28" stroke="#f7f9fc" stroke-width="2.4" stroke-linejoin="round" fill="none"/>
<path d="M6 19H13L15 17 18 23 20 19H26" fill="none" stroke="#ffba42" stroke-width="2.4" stroke-linejoin="round"/>
</svg>"""


def make_mark():
    """Из той же геометрии готовим знак без подложки для окон и печати."""
    svg = QSvgRenderer(str(HERE / "Garage.svg"))
    if not svg.elementExists("pulse-car"):
        raise ValueError("Нет контура Garage Lab")
    image = QImage(960, 480, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    with QPainter(image) as p:
        svg.render(p, "pulse-car", QRectF(0, 0, 960, 480))
    mark = image.scaled(240, 120, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    if not mark.save(str(HERE.parent / "garage" / "brand.png")):
        raise OSError("Не удалось сохранить логотип Garage Lab")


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
    make_mark()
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
