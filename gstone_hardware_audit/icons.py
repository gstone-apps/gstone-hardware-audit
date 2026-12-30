# gStone Hardware Audit — household hardware inventory for insurance records.
# Copyright (C) 2026 Wayne Fletcher (gStone)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Window and panel icon for the main app and the collector."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

ICON_NAME = "gstone-hardware-audit"
SVG_NAME = "gstone-hardware-audit.svg"
PNG_NAME = "gstone-hardware-audit.png"
DESKTOP_FILE_NAME = "gstone-hardware-audit"
ICON_SIZES = (16, 22, 24, 32, 48, 64, 128, 256)


def _package_dir() -> Path:
    return Path(__file__).resolve().parent


def icon_candidates() -> list[Path]:
    """Places the packaged icon may live, source tree first."""
    package = _package_dir()
    paths = [
        package / "assets" / SVG_NAME,
        package / "assets" / PNG_NAME,
        package.parent / "packaging" / SVG_NAME,
    ]
    appdir = os.environ.get("APPDIR", "").strip()
    if appdir:
        root = Path(appdir)
        paths.extend(
            [
                root / SVG_NAME,
                root / PNG_NAME,
                root / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps" / SVG_NAME,
                root / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps" / PNG_NAME,
            ]
        )
    return paths


def icon_file() -> Path | None:
    for path in icon_candidates():
        if path.is_file():
            return path
    return None


def _blank(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    return image


def render_image(size: int) -> QImage | None:
    path = icon_file()
    if path is None:
        pixmap = QIcon.fromTheme(ICON_NAME).pixmap(size, size)
        if pixmap.isNull():
            return None
        return pixmap.toImage()
    image = _blank(size)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if path.suffix.lower() == ".svg":
        renderer = QSvgRenderer(str(path))
        if not renderer.isValid():
            painter.end()
            return None
        renderer.render(painter, QRectF(0, 0, size, size))
    else:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            painter.end()
            return None
        painter.drawPixmap(0, 0, size, size, pixmap)
    painter.end()
    return image


def app_icon() -> QIcon:
    icon = QIcon()
    path = icon_file()
    if path is not None:
        icon.addFile(str(path))
    for size in ICON_SIZES:
        image = render_image(size)
        if image is None:
            continue
        icon.addPixmap(QPixmap.fromImage(image))
    if icon.isNull():
        return QIcon.fromTheme(ICON_NAME)
    return icon


def apply_app_icon(app: QApplication | None = None) -> QIcon:
    """Use the Hardware Audit icon on the window, Alt+Tab, and the panel."""
    instance = app or QApplication.instance()
    icon = app_icon()
    if instance is not None:
        instance.setDesktopFileName(DESKTOP_FILE_NAME)
        if not icon.isNull():
            instance.setWindowIcon(icon)
    return icon
