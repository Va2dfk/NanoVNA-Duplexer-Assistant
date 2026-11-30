from __future__ import annotations

from pathlib import Path
from struct import pack

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


def main() -> None:
    app = QGuiApplication([])
    svg_path = Path("assets/app_icon.svg")
    ico_path = Path("assets/app_icon.ico")
    renderer = QSvgRenderer(str(svg_path))
    png_entries = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        byte_array = QByteArray()
        buffer = QBuffer(byte_array)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        pixmap.save(buffer, "PNG")
        png_entries.append((size, bytes(byte_array)))

    header = pack("<HHH", 0, 1, len(png_entries))
    directory = bytearray()
    offset = 6 + len(png_entries) * 16
    data = bytearray()
    for size, png in png_entries:
        directory.extend(pack("<BBBBHHII", 0 if size == 256 else size, 0 if size == 256 else size, 0, 0, 1, 32, len(png), offset))
        data.extend(png)
        offset += len(png)
    ico_path.write_bytes(header + directory + data)


if __name__ == "__main__":
    main()
