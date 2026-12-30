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

"""Dialog margins, text-based minimum sizes, and wrapping button rows."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QLabel,
    QLayout,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)

DIALOG_MARGIN = 20
DIALOG_SPACING = 12
MESSAGE_TEXT_WIDTH = 420
MESSAGE_ICON_MAX_WIDTH = 64


class FlowLayout(QLayout):
    """Left-to-right layout that wraps onto the next line instead of clipping."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 8) -> None:
        super().__init__(parent)
        self._items: list = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802
        width = 0
        height = 0
        space = self.spacing()
        for index, item in enumerate(self._items):
            hint = item.sizeHint()
            width += hint.width()
            if index:
                width += space
            height = max(height, hint.height())
        margins = self.contentsMargins()
        return QSize(
            width + margins.left() + margins.right(),
            height + margins.top() + margins.bottom(),
        )

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        right_limit = rect.x() + rect.width() - margins.right()
        x = rect.x() + margins.left()
        y = rect.y() + margins.top()
        line_height = 0
        space = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + space
            if next_x - space > right_limit and line_height > 0:
                x = rect.x() + margins.left()
                y = y + line_height + space
                next_x = x + hint.width() + space
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        used = (y + line_height + margins.bottom()) - rect.y()
        return max(0, used)


def visible_label(text: str) -> str:
    """Return the label Qt shows after treating & as a mnemonic marker."""
    visible: list[str] = []
    index = 0
    raw = text or ""
    while index < len(raw):
        if raw[index] == "&":
            if index + 1 < len(raw) and raw[index + 1] == "&":
                visible.append("&")
                index += 2
                continue
            index += 1
            continue
        visible.append(raw[index])
        index += 1
    return "".join(visible)


def text_pixel_width(widget: QWidget, text: str) -> int:
    metrics = QFontMetrics(widget.font())
    return metrics.horizontalAdvance(visible_label(text).replace("\n", " "))


def fit_text_widget(widget: QWidget) -> None:
    """Keep a control at least as wide and tall as its own text."""
    widget.ensurePolished()
    hint = widget.sizeHint()
    widget.setMinimumWidth(max(widget.minimumWidth(), hint.width()))
    widget.setMinimumHeight(max(widget.minimumHeight(), hint.height()))
    if isinstance(widget, (QPushButton, QToolButton, QCheckBox)):
        widget.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)


def fit_combo(combo: QComboBox) -> None:
    combo.ensurePolished()
    metrics = QFontMetrics(combo.font())
    widest = metrics.horizontalAdvance(combo.currentText() or "")
    for index in range(combo.count()):
        widest = max(widest, metrics.horizontalAdvance(combo.itemText(index)))
    extra = 48
    combo.setMinimumWidth(max(combo.minimumWidth(), widest + extra, combo.sizeHint().width()))
    combo.setMinimumHeight(max(combo.minimumHeight(), combo.sizeHint().height()))


def fit_label(label: QLabel) -> None:
    label.ensurePolished()
    text = label.text() or ""
    if not text or text.startswith("<"):
        return
    if label.wordWrap():
        width = label.width()
        if width < 40:
            return
        needed = label.heightForWidth(width)
        if needed > 0:
            label.setMinimumHeight(max(label.minimumHeight(), needed))
        return
    label.setMinimumWidth(max(label.minimumWidth(), label.sizeHint().width()))
    label.setMinimumHeight(max(label.minimumHeight(), label.sizeHint().height()))


def fit_dialog_contents(root: QWidget) -> None:
    """Set minimum sizes from the text of every button, checkbox, combo, and label."""
    for widget in root.findChildren(QAbstractButton):
        fit_text_widget(widget)
    for combo in root.findChildren(QComboBox):
        fit_combo(combo)
    for label in root.findChildren(QLabel):
        fit_label(label)


def apply_dialog_margins(widget: QWidget) -> None:
    layout = widget.layout()
    if layout is not None:
        layout.setContentsMargins(DIALOG_MARGIN, DIALOG_MARGIN, DIALOG_MARGIN, DIALOG_MARGIN)
        if layout.spacing() < DIALOG_SPACING:
            layout.setSpacing(DIALOG_SPACING)


def _message_text_width(box: QMessageBox) -> int:
    width = MESSAGE_TEXT_WIDTH
    screen = box.screen() or QApplication.primaryScreen()
    if screen is None:
        return width
    available = screen.availableGeometry().width()
    # Leave room for the icon, margins, and a little space at the screen edge.
    fitted = available - 120
    if fitted < width:
        return max(240, fitted)
    return width


_POLISHING_MESSAGE_BOX = False


def polish_message_box(box: QMessageBox) -> None:
    """Wrap message text at a fixed width, keep the icon tight, and stay on screen."""
    global _POLISHING_MESSAGE_BOX
    if _POLISHING_MESSAGE_BOX:
        return
    _POLISHING_MESSAGE_BOX = True
    try:
        _polish_message_box_now(box)
    finally:
        _POLISHING_MESSAGE_BOX = False


def _polish_message_box_now(box: QMessageBox) -> None:
    box.ensurePolished()
    apply_dialog_margins(box)
    text_width = _message_text_width(box)
    icon = box.findChild(QLabel, "qt_msgboxex_icon_label")
    if icon is not None:
        icon.setWordWrap(False)
        icon.setMinimumWidth(0)
        icon.setMaximumWidth(MESSAGE_ICON_MAX_WIDTH)
        hint = icon.sizeHint()
        icon_width = min(MESSAGE_ICON_MAX_WIDTH, max(hint.width(), 0))
        if icon.pixmap() is not None and not icon.pixmap().isNull():
            icon_width = min(MESSAGE_ICON_MAX_WIDTH, max(icon.pixmap().width(), hint.width(), 32))
        elif not icon.text():
            icon_width = 0
        icon.setFixedWidth(icon_width)
        if hint.height() > 0:
            icon.setMinimumHeight(hint.height())
    for name in ("qt_msgbox_label", "qt_msgbox_informativelabel"):
        label = box.findChild(QLabel, name)
        if label is None:
            continue
        if not (label.text() or "").strip() and name == "qt_msgbox_informativelabel":
            continue
        label.setWordWrap(True)
        label.setMinimumWidth(text_width)
        label.setMaximumWidth(text_width)
        label.setFixedWidth(text_width)
        needed = label.heightForWidth(text_width)
        if needed > 0:
            label.setMinimumHeight(needed)
        label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
    for widget in box.findChildren(QAbstractButton):
        fit_text_widget(widget)
    box.setMinimumWidth(0)
    box.setMaximumWidth(16777215)
    box.adjustSize()
    hint = box.sizeHint().expandedTo(box.minimumSizeHint())
    screen = box.screen() or QApplication.primaryScreen()
    max_width = hint.width()
    max_height = hint.height()
    if screen is not None:
        available = screen.availableGeometry()
        max_width = min(max_width, max(320, available.width() - 24))
        max_height = min(max(hint.height(), box.minimumSizeHint().height()), max(200, available.height() - 24))
        box.setMaximumWidth(max(320, available.width() - 24))
        box.setMaximumHeight(max(200, available.height() - 24))
    box.resize(min(hint.width(), max_width), min(max(hint.height(), box.minimumSizeHint().height()), max_height))
    if screen is not None:
        available = screen.availableGeometry()
        frame = box.frameGeometry()
        x = min(max(frame.x(), available.x()), available.right() - frame.width() + 1)
        y = min(max(frame.y(), available.y()), available.bottom() - frame.height() + 1)
        box.move(max(available.x(), x), max(available.y(), y))


def polish_dialog(dialog: QWidget, *, default_size: QSize | None = None, grow_only: bool = False) -> None:
    """Give a dialog margins, text-based minima, and a size that fits its content."""
    if isinstance(dialog, QMessageBox):
        polish_message_box(dialog)
        return
    apply_dialog_margins(dialog)
    fit_dialog_contents(dialog)
    dialog.ensurePolished()
    if isinstance(dialog, QDialog):
        dialog.setSizeGripEnabled(True)
    hint = dialog.sizeHint().expandedTo(dialog.minimumSizeHint())
    min_hint = dialog.minimumSizeHint()
    min_width = max(dialog.minimumWidth(), min_hint.width())
    min_height = max(dialog.minimumHeight(), min_hint.height())
    dialog.setMinimumSize(min_width, min_height)
    target = default_size.expandedTo(hint) if default_size is not None else hint
    target = target.expandedTo(QSize(min_width, min_height))
    if grow_only:
        dialog.resize(max(dialog.width(), target.width()), max(dialog.height(), target.height()))
        return
    dialog.resize(target)


class FittedDialog(QDialog):
    """QDialog that sizes itself to its content and keeps control text visible."""

    default_size: QSize | None = None

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fitted_once = False
        self.setSizeGripEnabled(True)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._fitted_once:
            polish_dialog(self, default_size=self.default_size)
            self._fitted_once = True
            return
        polish_dialog(self, grow_only=True)


class _DialogPolishFilter(QObject):
    def eventFilter(self, watched, event):  # noqa: N802
        if isinstance(watched, QMessageBox) and event.type() in {
            QEvent.Type.Show,
            QEvent.Type.Polish,
            QEvent.Type.LayoutRequest,
        }:
            polish_message_box(watched)
            return False
        if event.type() == QEvent.Type.Show and isinstance(watched, QDialog):
            polish_dialog(watched, grow_only=True)
        return False


_POLISH_FILTER: _DialogPolishFilter | None = None


def install_dialog_polish(app: QApplication | None = None) -> None:
    """Resize message boxes and other dialogs so their labels and buttons fit."""
    global _POLISH_FILTER
    instance = app or QApplication.instance()
    if instance is None:
        return
    if _POLISH_FILTER is None:
        _POLISH_FILTER = _DialogPolishFilter(instance)
        instance.installEventFilter(_POLISH_FILTER)


def text_overflows(widget: QWidget) -> str | None:
    """Return a reason if this widget's text is wider than the widget."""
    if not widget.isVisible():
        return None
    if isinstance(widget, QLabel):
        text = widget.text() or ""
        if not text or text.startswith("<"):
            return None
        if widget.wordWrap():
            needed = widget.heightForWidth(max(widget.width(), 1))
            if needed > widget.height() + 2:
                return f"wrapped label is too short for its text: {text!r}"
            return None
        needed = text_pixel_width(widget, text)
        if needed > widget.width() + 1:
            return f"label text {text!r} is {needed}px wide in a {widget.width()}px widget"
        return None
    if isinstance(widget, (QAbstractButton, QComboBox)):
        hint = widget.sizeHint().width()
        if hint > widget.width() + 1:
            label = widget.text() if isinstance(widget, QAbstractButton) else widget.currentText()
            return f"{type(widget).__name__} {label!r} needs {hint}px but is {widget.width()}px wide"
        if isinstance(widget, QAbstractButton):
            needed = text_pixel_width(widget, widget.text())
            if needed > widget.width() + 1:
                return f"{type(widget).__name__} text {widget.text()!r} is wider than the widget"
        return None
    return None
