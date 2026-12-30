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

"""Friendly window for choosing a USB stick, cloud folder, or other folder."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gstone_hardware_audit.layout import FittedDialog, FlowLayout, fit_text_widget
from gstone_hardware_audit.collector_destinations import (
    EMPTY_USB_HINT,
    MOUNT_FAILED_HINT,
    CollectorDestination,
    UsbMountError,
    find_collector_destinations,
    resolve_destination_path,
)

WINDOW_TITLE = "Where do you want the collector?"
IMPORT_WINDOW_TITLE = "Where are the collector files?"
INTRO_TEXT = "Pick a USB drive or a cloud folder."
USE_DRIVE_TEXT = "Use this drive"
USE_FOLDER_TEXT = "Use this folder"


def choose_native_folder(parent: QWidget | None, start: str | None = None) -> str:
    """Open the system folder dialog. Native dialogs stay enabled."""
    return QFileDialog.getExistingDirectory(
        parent,
        "Choose another folder",
        start or str(Path.home()),
    )


class CollectorDestinationDialog(FittedDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        destinations: list[CollectorDestination] | None = None,
        finder: Callable[[], list[CollectorDestination]] | None = None,
        folder_chooser: Callable[[QWidget | None, str | None], str] | None = None,
        mounter: Callable[[str], Path] | None = None,
        mount_failed: Callable[[QWidget, str], None] | None = None,
        title: str = WINDOW_TITLE,
        intro: str = INTRO_TEXT,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.default_size = QSize(680, 500)
        self.setMinimumSize(560, 420)
        self._finder = finder or find_collector_destinations
        self._folder_chooser = folder_chooser or choose_native_folder
        self._mounter = mounter
        self._mount_failed = mount_failed or _show_mount_failed
        self._chosen: Path | None = None

        layout = QVBoxLayout(self)
        self.intro_label = QLabel(intro)
        self.intro_label.setWordWrap(True)
        layout.addWidget(self.intro_label)

        self.list = QListWidget()
        self.list.itemSelectionChanged.connect(self._sync_buttons)
        self.list.itemDoubleClicked.connect(self._accept_current)
        layout.addWidget(self.list, 1)

        self.empty_hint = QLabel(EMPTY_USB_HINT)
        self.empty_hint.setObjectName("muted")
        self.empty_hint.setWordWrap(True)
        layout.addWidget(self.empty_hint)

        actions = FlowLayout(spacing=8)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh)
        self.other_btn = QPushButton("Choose another folder…")
        self.other_btn.clicked.connect(self.choose_another_folder)
        for widget in (self.refresh_btn, self.other_btn):
            fit_text_widget(widget)
            actions.addWidget(widget)
        layout.addLayout(actions)

        buttons = QDialogButtonBox()
        self.use_btn = buttons.addButton(USE_FOLDER_TEXT, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._accept_current)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if destinations is None:
            self.refresh()
        else:
            self._fill(destinations)

    def chosen_path(self) -> Path | None:
        return self._chosen

    def visible_labels(self) -> list[str]:
        labels: list[str] = []
        for index in range(self.list.count()):
            item = self.list.item(index)
            if item is not None:
                labels.append(item.text())
        return labels

    def refresh(self) -> None:
        self._fill(self._finder())

    def choose_another_folder(self) -> None:
        chosen = self._folder_chooser(self, str(Path.home()))
        if not chosen:
            return
        self._chosen = Path(chosen)
        self.accept()

    def _fill(self, destinations: list[CollectorDestination]) -> None:
        self.list.clear()
        usb_found = False
        for dest in destinations:
            item = QListWidgetItem(dest.label)
            item.setData(Qt.ItemDataRole.UserRole, dest)
            self.list.addItem(item)
            if dest.kind == "usb":
                usb_found = True
        self.empty_hint.setVisible(not usb_found)
        if self.list.count() == 1:
            self.list.setCurrentRow(0)
        self._sync_buttons()

    def _current_destination(self) -> CollectorDestination | None:
        item = self.list.currentItem()
        if item is None:
            return None
        dest = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(dest, CollectorDestination):
            return dest
        return None

    def _sync_buttons(self) -> None:
        dest = self._current_destination()
        self.use_btn.setEnabled(dest is not None)
        if dest is not None and dest.kind == "usb":
            self.use_btn.setText(USE_DRIVE_TEXT)
        else:
            self.use_btn.setText(USE_FOLDER_TEXT)
        fit_text_widget(self.use_btn)

    def _accept_current(self) -> None:
        dest = self._current_destination()
        if dest is None:
            return
        try:
            path = resolve_destination_path(dest, mounter=self._mounter)
        except UsbMountError:
            self._mount_failed(self, MOUNT_FAILED_HINT)
            return
        self._chosen = path
        self.accept()


def _show_mount_failed(parent: QWidget, message: str) -> None:
    title = parent.windowTitle() if parent is not None else WINDOW_TITLE
    QMessageBox.warning(parent, title, message)


def choose_drive_or_folder(
    parent: QWidget | None = None,
    *,
    title: str = WINDOW_TITLE,
    intro: str = INTRO_TEXT,
    dialog_factory: Callable[..., CollectorDestinationDialog] | None = None,
) -> Path | None:
    """Open the shared USB, cloud, and folder picker. Returns the chosen folder."""
    factory = dialog_factory or CollectorDestinationDialog
    dialog = factory(parent, title=title, intro=intro)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.chosen_path()
