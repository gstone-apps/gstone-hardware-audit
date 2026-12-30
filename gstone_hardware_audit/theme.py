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

"""Light and dark palettes."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication

DARK = {
    "bg": "#12161c",
    "text": "#f3f5f7",
    "muted": "#b7c0ca",
    "accent": "#2ad4bf",
    "accent_text": "#04241f",
    "card": "#1a2028",
    "border": "#3a4350",
    "row_alt": "#182028",
    "input": "#222831",
}

LIGHT = {
    "bg": "#f6f3ec",
    "text": "#1b1916",
    "muted": "#5e584e",
    "accent": "#0e8f78",
    "accent_text": "#f4fffc",
    "card": "#fffdf8",
    "border": "#d9d0c3",
    "row_alt": "#efeae1",
    "input": "#fffdf8",
}


def _indicator_dir() -> Path:
    root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    folder = root / "gstone-hardware-audit" / "indicators"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _checkbox_pixmap(fill: str, border: str, tick: str | None) -> QPixmap:
    size = 22
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(fill))
    painter.setPen(QPen(QColor(border), 2))
    painter.drawRoundedRect(2, 2, size - 4, size - 4, 4, 4)
    if tick:
        path = QPainterPath()
        path.moveTo(QPointF(6.0, 11.5))
        path.lineTo(QPointF(9.5, 15.2))
        path.lineTo(QPointF(16.2, 7.2))
        painter.setPen(QPen(QColor(tick), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
    painter.end()
    return pixmap


def _checkbox_urls(dark: bool) -> dict[str, str]:
    palette = DARK if dark else LIGHT
    theme = "dark" if dark else "light"
    folder = _indicator_dir()
    files = {
        "off": (palette["input"], palette["text"], None),
        "on": (palette["accent"], palette["accent"], palette["accent_text"]),
        "off_disabled": (palette["card"], palette["border"], None),
        "on_disabled": (palette["border"], palette["border"], palette["muted"]),
    }
    urls: dict[str, str] = {}
    app_ready = QApplication.instance() is not None
    for name, (fill, border, tick) in files.items():
        path = folder / f"checkbox-{theme}-{name}.png"
        if app_ready:
            _checkbox_pixmap(fill, border, tick).save(str(path), "PNG")
        urls[name] = path.as_posix()
    return urls


def stylesheet(dark: bool) -> str:
    c = DARK if dark else LIGHT
    boxes = _checkbox_urls(dark)
    return f"""
    QWidget {{
        background: {c["bg"]};
        color: {c["text"]};
        font-size: 14pt;
    }}
    QMainWindow, QDialog, QMessageBox {{
        background: {c["bg"]};
    }}
    QMessageBox QLabel {{
        background: transparent;
        color: {c["text"]};
    }}
    QMessageBox QLabel#qt_msgbox_label,
    QMessageBox QLabel#qt_msgbox_informativelabel {{
        min-width: 420px;
        max-width: 420px;
    }}
    QMessageBox QLabel#qt_msgboxex_icon_label {{
        min-width: 0px;
        max-width: 64px;
    }}
    QTextBrowser, QTextEdit {{
        background: {c["card"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        border-radius: 6px;
        padding: 8px;
    }}
    QLabel {{
        background: transparent;
        color: {c["text"]};
    }}
    QLabel#muted {{
        color: {c["muted"]};
        font-size: 13pt;
    }}
    QPushButton {{
        background: {c["card"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        border-radius: 6px;
        padding: 8px 14px;
        min-height: 28px;
    }}
    QPushButton:hover {{
        border-color: {c["accent"]};
    }}
    QPushButton#accent {{
        background: {c["accent"]};
        color: {c["accent_text"]};
        border: 1px solid {c["accent"]};
        font-weight: 600;
    }}
    QLineEdit, QComboBox, QTextEdit, QDateEdit, QDoubleSpinBox, QSpinBox {{
        background: {c["input"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        border-radius: 6px;
        padding: 6px 8px;
        min-height: 28px;
        selection-background-color: {c["accent"]};
        selection-color: {c["accent_text"]};
    }}
    QTableWidget, QTreeWidget, QListWidget {{
        background: {c["card"]};
        alternate-background-color: {c["row_alt"]};
        color: {c["text"]};
        gridline-color: {c["border"]};
        border: 1px solid {c["border"]};
        font-size: 13pt;
    }}
    QProgressBar {{
        background: {c["input"]};
        border: 1px solid {c["border"]};
        border-radius: 6px;
        text-align: center;
        min-height: 22px;
    }}
    QProgressBar::chunk {{
        background: {c["accent"]};
        border-radius: 6px;
    }}
    QCheckBox {{
        background: transparent;
        spacing: 10px;
        min-height: 28px;
        padding: 4px 0px;
        color: {c["text"]};
    }}
    QCheckBox::indicator,
    QListWidget::indicator,
    QTreeView::indicator,
    QTableView::indicator {{
        width: 22px;
        height: 22px;
    }}
    QCheckBox::indicator:unchecked,
    QListWidget::indicator:unchecked,
    QTreeView::indicator:unchecked,
    QTableView::indicator:unchecked {{
        image: url("{boxes["off"]}");
    }}
    QCheckBox::indicator:checked,
    QListWidget::indicator:checked,
    QTreeView::indicator:checked,
    QTableView::indicator:checked {{
        image: url("{boxes["on"]}");
    }}
    QCheckBox::indicator:unchecked:disabled,
    QListWidget::indicator:unchecked:disabled {{
        image: url("{boxes["off_disabled"]}");
    }}
    QCheckBox::indicator:checked:disabled,
    QListWidget::indicator:checked:disabled {{
        image: url("{boxes["on_disabled"]}");
    }}
    QHeaderView::section {{
        background: {c["card"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        padding: 8px;
        font-size: 13pt;
        font-weight: 600;
    }}
    QTableWidget::item, QTreeWidget::item {{
        padding: 8px;
    }}
    QScrollBar:vertical {{
        background: {c["bg"]};
        width: 14px;
    }}
    QScrollBar:horizontal {{
        background: {c["bg"]};
        height: 14px;
    }}
    QToolTip {{
        background: {c["card"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
    }}
    QToolBar {{
        background: {c["bg"]};
        border: none;
        spacing: 8px;
        padding: 0px;
    }}
    QToolButton {{
        background: {c["card"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        border-radius: 6px;
        padding: 8px 14px;
        min-height: 28px;
    }}
    QToolButton:hover {{
        border-color: {c["accent"]};
    }}
    QToolButton::menu-indicator {{
        image: none;
        width: 0px;
    }}
    QMenu {{
        background: {c["card"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        padding: 6px;
    }}
    QMenu::item {{
        padding: 8px 18px;
    }}
    QMenu::item:selected {{
        background: {c["accent"]};
        color: {c["accent_text"]};
    }}
    """
