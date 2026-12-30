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

"""Find Devices results window."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gstone_hardware_audit import APP_NAME
from gstone_hardware_audit.discovery import (
    PROGRESS_MESSAGE,
    DiscoveredDevice,
    DiscoveryResult,
    discover_devices,
    item_from_device,
    load_ignored_keys,
    save_ignored_keys,
    save_last_discovery,
    ssh_target_for_device,
)
from gstone_hardware_audit.layout import FittedDialog, FlowLayout, fit_text_widget
from gstone_hardware_audit.theme import DARK, LIGHT

DISCOVERY_COLUMNS = (
    "Name",
    "IP",
    "Maker",
    "Type",
    "SSH open",
    "Already in inventory",
)
DISCOVERY_WIDTHS = (220, 160, 140, 110, 110, 180)


class DiscoveryWorker(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(object)
    finished_err = Signal(str)

    def __init__(self, items: list[dict], allow_large: bool) -> None:
        super().__init__()
        self._items = items
        self._allow_large = allow_large

    def run(self) -> None:
        try:
            result = discover_devices(
                self._items,
                allow_large=self._allow_large,
                progress=lambda percent, message: self.progress.emit(percent, message),
            )
        except Exception:
            self.finished_err.emit("Could not look around the network. Check Wi-Fi and try again.")
            return
        self.finished_ok.emit(result)


class DiscoveryDialog(FittedDialog):
    deep_scan_requested = Signal(str)
    add_item_requested = Signal(dict)
    add_items_requested = Signal(list)

    def __init__(
        self,
        parent: QWidget | None,
        items: list[dict],
        *,
        dark: bool = True,
        allow_large: bool = False,
        demo_devices: list | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Find Devices on My Network")
        self.default_size = QSize(1040, 640)
        self.setMinimumSize(980, 560)
        self._items = items
        self._dark = dark
        self._devices: list[DiscoveredDevice] = []
        self._worker: DiscoveryWorker | None = None
        layout = QVBoxLayout(self)
        self.status = QLabel(PROGRESS_MESSAGE)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.table = QTableWidget(0, len(DISCOVERY_COLUMNS))
        self.table.setHorizontalHeaderLabels(list(DISCOVERY_COLUMNS))
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionsMovable(False)
        header.setMinimumSectionSize(60)
        for index in range(len(DISCOVERY_COLUMNS)):
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(index, DISCOVERY_WIDTHS[index])
        layout.addWidget(self.table, 1)
        hint = QLabel(
            "Deep Scan collects serial numbers from a computer that has SSH open. "
            "Add as Item is for TVs, printers, phones, and other devices. "
            "Ignore hides a device next time."
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        layout.addWidget(hint)
        buttons = FlowLayout(spacing=8)
        self.deep_btn = QPushButton("Deep Scan")
        self.deep_btn.clicked.connect(self.deep_scan_selected)
        self.add_btn = QPushButton("Add as Item")
        self.add_btn.clicked.connect(self.add_selected_item)
        self.add_many_btn = QPushButton("Add selected as items")
        self.add_many_btn.clicked.connect(self.add_selected_items)
        self.ignore_btn = QPushButton("Ignore")
        self.ignore_btn.clicked.connect(self.ignore_selected)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.accept)
        for widget in (self.deep_btn, self.add_btn, self.add_many_btn, self.ignore_btn, self.close_btn):
            fit_text_widget(widget)
            buttons.addWidget(widget)
        layout.addLayout(buttons)
        self.table.itemSelectionChanged.connect(self._refresh_actions)
        self._refresh_actions()
        if demo_devices is not None:
            self._show_demo_devices(demo_devices)
        else:
            self._start(allow_large)

    def _show_demo_devices(self, devices: list) -> None:
        self._devices = list(devices)
        self._fill_table()
        count = len(self._devices)
        noun = "device" if count == 1 else "devices"
        self.status.setText(f"Found {count} {noun} on your network.")
        self.progress.setValue(100)
        self._set_busy(False)

    def _start(self, allow_large: bool) -> None:
        self._set_busy(True)
        worker = DiscoveryWorker(self._items, allow_large)
        self._worker = worker
        worker.progress.connect(self._on_progress)
        worker.finished_ok.connect(self._on_finished)
        worker.finished_err.connect(self._on_failed)
        worker.finished.connect(self._worker_finished)
        worker.start()

    def _set_busy(self, busy: bool) -> None:
        self.deep_btn.setEnabled(not busy)
        self.add_btn.setEnabled(not busy)
        self.add_many_btn.setEnabled(not busy)
        self.ignore_btn.setEnabled(not busy)
        if busy:
            self.status.setText(PROGRESS_MESSAGE)
        self._refresh_actions()

    def _on_progress(self, percent: int, message: str) -> None:
        self.progress.setValue(max(0, min(100, percent)))
        self.status.setText(message)

    def _on_failed(self, message: str) -> None:
        self._set_busy(False)
        self.status.setText(message)
        QMessageBox.warning(self, APP_NAME, message)

    def _on_finished(self, result: object) -> None:
        if not isinstance(result, DiscoveryResult):
            self._on_failed("Could not look around the network. Check Wi-Fi and try again.")
            return
        if result.needs_large_confirm:
            answer = QMessageBox.question(
                self,
                APP_NAME,
                "This network is larger than a typical home network. Look around anyway?",
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._start(True)
                return
            self.status.setText("Network look-around cancelled.")
            self.progress.setValue(0)
            self._set_busy(False)
            return
        self._devices = list(result.devices)
        save_last_discovery(self._devices)
        self._fill_table()
        count = len(self._devices)
        noun = "device" if count == 1 else "devices"
        self.status.setText(f"Found {count} {noun} on your network.")
        self.progress.setValue(100)
        self._set_busy(False)

    def _worker_finished(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()

    def _fill_table(self) -> None:
        palette = DARK if self._dark else LIGHT
        self.table.setRowCount(len(self._devices))
        for row, device in enumerate(self._devices):
            values = (
                device.name or device.ip,
                device.ip,
                device.maker,
                "Computer" if device.ssh_open else device.type_guess or "Device",
                "✓" if device.ssh_open else "",
                "✓" if device.already_in_inventory else "",
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.ItemDataRole.UserRole, row)
                if not device.online:
                    cell.setForeground(QBrush(QColor(palette["muted"])))
                self.table.setItem(row, column, cell)
        self._refresh_actions()

    def selected_devices(self) -> list[DiscoveredDevice]:
        rows = sorted({index.row() for index in self.table.selectedIndexes()})
        chosen: list[DiscoveredDevice] = []
        for row in rows:
            if 0 <= row < len(self._devices):
                chosen.append(self._devices[row])
        return chosen

    def _refresh_actions(self) -> None:
        busy = self._worker is not None and self._worker.isRunning()
        selected = self.selected_devices()
        one = selected[0] if len(selected) == 1 else None
        self.deep_btn.setEnabled(not busy and one is not None and one.ssh_open and one.online)
        self.add_btn.setEnabled(not busy and one is not None)
        self.add_many_btn.setEnabled(not busy and len(selected) >= 1)
        self.ignore_btn.setEnabled(not busy and len(selected) >= 1)

    def deep_scan_selected(self) -> None:
        selected = self.selected_devices()
        if len(selected) != 1:
            QMessageBox.information(self, APP_NAME, "Select one computer to deep scan.")
            return
        device = selected[0]
        if not device.ssh_open:
            QMessageBox.information(self, APP_NAME, "Deep Scan is only for computers with SSH open.")
            return
        target = ssh_target_for_device(device)
        self.deep_scan_requested.emit(target or device.ip)

    def add_selected_item(self) -> None:
        selected = self.selected_devices()
        if len(selected) != 1:
            QMessageBox.information(self, APP_NAME, "Select one device to add.")
            return
        self.add_item_requested.emit(item_from_device(selected[0]))

    def add_selected_items(self) -> None:
        selected = self.selected_devices()
        if not selected:
            QMessageBox.information(self, APP_NAME, "Select one or more devices to add.")
            return
        self.add_items_requested.emit([item_from_device(device) for device in selected])

    def ignore_selected(self) -> None:
        selected = self.selected_devices()
        if not selected:
            QMessageBox.information(self, APP_NAME, "Select a device to ignore.")
            return
        keys = load_ignored_keys()
        for device in selected:
            if device.ignore_key:
                keys.add(device.ignore_key)
        save_ignored_keys(keys)
        ignored_rows = {id(device) for device in selected}
        self._devices = [device for device in self._devices if id(device) not in ignored_rows]
        save_last_discovery(self._devices)
        self._fill_table()
        self.status.setText("Ignored devices will stay hidden next time. Settings can clear the ignored list.")

    def refresh_inventory(self, items: list[dict]) -> None:
        self._items = items
        from gstone_hardware_audit.discovery import match_inventory

        for device in self._devices:
            matched, machine = match_inventory(device, items)
            device.already_in_inventory = matched
            if machine:
                device.inventory_machine = machine
        self._fill_table()

    def closeEvent(self, event) -> None:  # noqa: N802
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.requestInterruption()
            worker.wait(1500)
        super().closeEvent(event)
