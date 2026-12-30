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

"""Saved-and-eject pop-up used after writing to a USB stick."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QMessageBox, QWidget

from gstone_hardware_audit.layout import polish_message_box
from gstone_hardware_audit.usb_eject import (
    CLOSE_EJECT_BUTTON,
    COLLECTOR_SAVED_EJECT_MESSAGE,
    EJECT_BUTTON,
    SAVED_EJECT_MESSAGE,
    EjectError,
    eject_drive_for_path,
    flush_saved_path,
    start_close_and_eject,
)


def show_saved_eject_dialog(
    parent: QWidget | None,
    title: str,
    path: Path,
    *,
    safe_message: str,
    extra_text: str = "",
    eject_fn=None,
) -> None:
    """Ask the user to eject the stick, then say when it is safe to unplug."""
    eject = eject_fn or eject_drive_for_path
    body = SAVED_EJECT_MESSAGE
    extra = (extra_text or "").strip()
    if extra:
        body = f"{extra}\n\n{SAVED_EJECT_MESSAGE}"
    while True:
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(title)
        box.setText(body)
        eject_btn = box.addButton(EJECT_BUTTON, QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Close", QMessageBox.ButtonRole.RejectRole)
        polish_message_box(box)
        box.exec()
        if box.clickedButton() is not eject_btn:
            return
        try:
            eject(path)
        except EjectError as exc:
            warn = QMessageBox(parent)
            warn.setIcon(QMessageBox.Icon.Warning)
            warn.setWindowTitle(title)
            warn.setText(str(exc))
            warn.setStandardButtons(QMessageBox.StandardButton.Ok)
            polish_message_box(warn)
            warn.exec()
            continue
        done = QMessageBox(parent)
        done.setIcon(QMessageBox.Icon.Information)
        done.setWindowTitle(title)
        done.setText(safe_message)
        done.setStandardButtons(QMessageBox.StandardButton.Ok)
        polish_message_box(done)
        done.exec()
        return


def show_collector_close_eject_dialog(
    parent: QWidget | None,
    title: str,
    path: Path,
    *,
    start_fn=None,
) -> bool:
    """Ask the collector user to close and eject, then start the detached helper."""
    start = start_fn or start_close_and_eject
    while True:
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(title)
        box.setText(COLLECTOR_SAVED_EJECT_MESSAGE)
        eject_btn = box.addButton(CLOSE_EJECT_BUTTON, QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Close", QMessageBox.ButtonRole.RejectRole)
        polish_message_box(box)
        box.exec()
        if box.clickedButton() is not eject_btn:
            return False
        try:
            flush_saved_path(path)
            start(path)
        except EjectError as exc:
            warn = QMessageBox(parent)
            warn.setIcon(QMessageBox.Icon.Warning)
            warn.setWindowTitle(title)
            warn.setText(str(exc))
            warn.setStandardButtons(QMessageBox.StandardButton.Ok)
            polish_message_box(warn)
            warn.exec()
            continue
        return True
