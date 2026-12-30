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

"""Main window, item dialogs, and Settings."""

from __future__ import annotations

import os
import socket
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QImage, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gstone_hardware_audit import APP_NAME, __version__
from gstone_hardware_audit.icons import apply_app_icon
from gstone_hardware_audit.collector_dest_ui import (
    IMPORT_WINDOW_TITLE,
    WINDOW_TITLE,
    choose_drive_or_folder,
)
from gstone_hardware_audit.collector_format import (
    COLLECTOR_APPIMAGE_NAME,
    CollectorFormatError,
    USB_EXECUTE_HINT,
    collector_import_folder,
    find_collector_files,
    folder_is_fat32,
    folder_may_need_execute_permission,
    is_collector_payload,
    items_from_collector_document,
    prepare_collector_folder,
)
from gstone_hardware_audit.usb_stick_guide import (
    FAT32_CANNOT_RUN_MESSAGE,
    GUIDE_SAVED_MESSAGE,
    UsbStickGuideError,
    open_guide_pdf,
    save_guide_pdf_to_downloads,
)
from gstone_hardware_audit.messages import show_saved_eject_dialog
from gstone_hardware_audit.usb_eject import (
    PREPARE_FOLDER_READY_MESSAGE,
    PREPARE_STICK_READY_MESSAGE,
    SAFE_TO_UNPLUG_BACKUP,
    SAFE_TO_UNPLUG_OTHER,
    flush_saved_path,
    path_is_on_removable_drive,
)
from gstone_hardware_audit.discovery import (
    clear_ignored_keys,
    discovered_scan_machines,
    load_ignored_keys,
    load_last_discovery,
)
from gstone_hardware_audit.discovery_ui import DiscoveryDialog
from gstone_hardware_audit.backup import (
    BackupError,
    backup_list,
    items_from_backup,
    list_backups,
    maybe_auto_backup,
    restore_merge,
    restore_replace,
)
from gstone_hardware_audit.export import (
    export_csv,
    export_html,
    export_pdf,
    pdf_filename,
    pdf_report_title,
)
from gstone_hardware_audit.gstone_config import (
    BACKUP_TIP,
    backup_folder_label,
    configured_backup_dir,
    set_backup_dir,
)
from gstone_hardware_audit.inventory import (
    CATEGORIES,
    SERIAL_HINT,
    SOURCE_MANUAL,
    SOURCE_NETWORK,
    attached_devices,
    blank_item,
    child_items,
    dedupe_items,
    format_money,
    format_uk_date,
    inventory_document,
    inventory_machine_names,
    items_for_machine,
    items_from_document,
    machine_name_for_item,
    merge_items,
    migrate_loaded_items,
    parse_value,
    relink_parents,
    stored_serial,
    summary_counts,
    total_value,
    tree_groups,
    uk_today,
)
from gstone_hardware_audit.remote_scanner import (
    REMOTE_SERIAL_PROMPT,
    RemoteScanError,
    host_alias_from_label,
    load_ssh_config_endpoints,
    load_ssh_config_hosts,
    ordered_remote_hosts,
    probe_ssh_config_hosts,
    remote_host_label,
    scan_remote,
    validate_ssh_target,
)
from gstone_hardware_audit.scanner import (
    PASSWORD_PROMPT_MESSAGE,
    last_admin_serial_error,
    scan_machine,
)
from gstone_hardware_audit.storage import (
    INVENTORY_UNREADABLE_MESSAGE,
    InventoryReadError,
    atomic_write_json,
    inventory_path,
    load_json,
    load_own_inventory,
    ui_settings_path,
)
from gstone_hardware_audit.layout import (
    FittedDialog,
    FlowLayout,
    fit_combo,
    fit_dialog_contents,
    fit_text_widget,
    visible_label,
)
from gstone_hardware_audit.demo import (
    demo_discovery_devices,
    demo_local_scan_items,
    demo_mode,
)
from gstone_hardware_audit.theme import DARK, LIGHT, stylesheet

SUPPORT_EMAIL = "gstoneapps@protonmail.com"
COFFEE_URL = "https://ko-fi.com/fletchgstoneapps"
COPYRIGHT_LINE = "© 2026 Wayne Fletcher (gStone)"
LICENCE_LINE = "GNU GPLv3"

TABLE_COLUMNS = (
    ("machine", "Machine"),
    ("category", "Category"),
    ("make", "Make"),
    ("model", "Model"),
    ("serial", "Serial"),
    ("details", "Details"),
    ("room", "Room"),
    ("purchase_date", "Purchase Date"),
    ("value", "Value"),
    ("notes", "Notes"),
    ("last_scanned", "Last Scanned"),
)

COLUMN_WIDTHS = (150, 140, 130, 190, 280, 280, 110, 140, 100, 180, 130)


def qt_visible_label(text: str) -> str:
    """Return the label Qt shows after treating & as a mnemonic marker."""
    return visible_label(text)

HELP_HTML = """
<style>
body { margin: 8px; }
h2 { margin-top: 0px; }
</style>
<h2>Using gStone Hardware Audit</h2>
<p>This app keeps a household list of computers, monitors, drives, network adapters, USB gear, Bluetooth devices, and other belongings, with serial numbers.</p>
<h3>Scan This Machine</h3>
<p>Click <b>Scan This Machine</b> to collect the PC or laptop, monitors, drives, network adapters, USB devices, paired Bluetooth devices, and external keyboards, mice, and wireless receivers on this computer. The PC appears as a main item. Internal drives, the built-in screen, and built-in network adapters sit underneath it. External monitors, USB drives, Bluetooth devices, and keyboards or mice appear directly beneath that computer. Bluetooth devices and wireless keyboards or mice are listed on a best-efforts basis: the app records what the computer reports. Make, model, and serial may be missing for some of those devices, so check the label or box and fill them in by hand. Linux often hides the motherboard serial until you approve an admin password. If the serial is not read, it stays empty and you can use <b>Read &amp; Add Serial Number</b>.</p>
<h3>Scan Remote PC</h3>
<p>Click <b>Scan Remote PC</b> to collect the same hardware list from another Linux machine over SSH, including paired Bluetooth devices. Bluetooth devices and wireless keyboards or mice on that machine are also listed on a best-efforts basis, so check the label or box and fill in any missing make, model, or serial by hand. The Host box starts empty. Open the list to pick a saved SSH host, shown with the address it points to, or a machine found by Find Devices. You can also type a name such as <code>user@192.168.1.50</code>. Key-based SSH login needs to be set up first. The optional sudo password is only used if that remote machine needs it to read the motherboard serial, and it is never stored.</p>
<h3>Find Devices</h3>
<p>Click <b>Find Devices</b> to look around your home network. The list shows the name, address, maker, and whether SSH is open. Deep Scan collects serial numbers from a computer. Add as Item is for TVs, printers, phones, and other devices. Ignore hides a device next time. Settings can clear the ignored list. This only looks; it does not log in unless you choose Deep Scan.</p>
<h3>Add other items</h3>
<p>Use <b>Add Item</b> for TVs, phones, headphones, consoles, cameras, tools, and anything else. Double-click a row, or select it and click <b>Edit Item</b>, to change Room, Purchase Date, Value, or Notes. Re-scanning a machine keeps those notes.</p>
<h3>Collector on another Linux computer</h3>
<p>Open <b>Collect &amp; Backup</b> and choose <b>Prepare Collector Folder…</b>. Pick a USB stick or a cloud folder from the list, or choose another folder. On the other Linux computer, double-click <b>gStone-Collector</b>. If nothing happens, right-click it, open Properties, tick Allow executing file as program, then double-click again. The collector saves a file in the scans folder. Bluetooth devices and wireless keyboards or mice collected that way are also best efforts, so fill in any missing make, model, or serial from the label or box. Then choose <b>Import from Folder…</b>, pick the same kind of USB stick or cloud folder, tick the computers to import, and confirm. If that drive or folder has a scans folder, the list opens from there. Collecting the same computer again updates the existing rows.</p>
<h3>Backup and restore</h3>
<p>Open <b>Collect &amp; Backup</b> and choose <b>Back Up My List…</b> to save the list and a PDF. Backups go to the shared gStone backup folder, unless you pick another drive or folder. <b>Restore or Merge a Saved List…</b> can replace the list or merge a backup into it. Older JSON lists still open, and older backups that contain photos still restore the list. Settings shows the backup folder and can turn the daily automatic backup off.</p>
<h3>Export</h3>
<p>Open <b>Export</b> and choose <b>CSV</b> for a spreadsheet, or <b>PDF</b> / <b>HTML</b> for a printable report with the date, item count, Last Scanned dates, and total estimated value. PDF can print the whole list, or just one machine. A single-machine PDF includes that computer, its internal parts, and its external, Bluetooth, and keyboard or mouse items. The machine name appears in the title and the file name.</p>
<h3>Search and columns</h3>
<p>Type in the search bar to filter by any text, or pick a category. Drag a column heading edge to resize any column.</p>
"""

HOW_IT_GATHERS_PNG = "how-it-gathers.png"
HOW_IT_GATHERS_ALT = (
    "How gStone Hardware Audit gathers household hardware: "
    "a network scan, a USB collector on other computers, and adding items by hand."
)


def how_it_gathers_png_candidates() -> list[Path]:
    """Places the gathering diagram may live, packaged assets first."""
    package = Path(__file__).resolve().parent
    paths = [
        package / "assets" / HOW_IT_GATHERS_PNG,
        package.parent / "docs" / "diagrams" / HOW_IT_GATHERS_PNG,
    ]
    appdir = os.environ.get("APPDIR", "").strip()
    if appdir:
        root = Path(appdir)
        paths.append(root / "opt" / "app" / "gstone_hardware_audit" / "assets" / HOW_IT_GATHERS_PNG)
    return paths


def find_how_it_gathers_png() -> Path | None:
    for path in how_it_gathers_png_candidates():
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def help_html(image_width: int = 820) -> str:
    """Help text with the gathering diagram at the top when the picture is present."""
    picture = find_how_it_gathers_png()
    if picture is None:
        return HELP_HTML
    width = max(280, int(image_width))
    image = (
        f'<p style="margin-top:0; margin-bottom:12px;">'
        f'<img src="{HOW_IT_GATHERS_PNG}" width="{width}" alt="{HOW_IT_GATHERS_ALT}">'
        f"</p>"
    )
    return HELP_HTML.replace(
        "<h2>Using gStone Hardware Audit</h2>",
        image + "<h2>Using gStone Hardware Audit</h2>",
        1,
    )


def configure_tree_header(header: QHeaderView) -> None:
    header.setStretchLastSection(False)
    header.setSectionsMovable(False)
    header.setMinimumSectionSize(60)
    for index in range(header.count()):
        header.setSectionResizeMode(index, QHeaderView.ResizeMode.Interactive)


class ItemDialog(FittedDialog):
    def __init__(self, parent: QWidget | None, item: dict | None = None, *, editing: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Item" if editing else "Add Item")
        self.default_size = QSize(680, 720)
        self.setMinimumWidth(560)
        self._editing = editing
        self._item = blank_item(**item) if item else blank_item(last_scanned=uk_today())
        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        self.category = QComboBox()
        self.category.addItems(CATEGORIES)
        self.machine = QLineEdit(self._item["machine"])
        self.make = QLineEdit(self._item["make"])
        self.model = QLineEdit(self._item["model"])
        self.serial = QLineEdit(self._item["serial"])
        self.details = QLineEdit(self._item["details"])
        self.room = QLineEdit(self._item["room"])
        self.purchase_date = QLineEdit(self._item["purchase_date"])
        self.purchase_date.setPlaceholderText("DD/MM/YYYY")
        self.value = QLineEdit("" if self._item["value"] is None else str(self._item["value"]))
        self.currency = QLineEdit(self._item["currency"] or "£")
        self.notes = QTextEdit(self._item["notes"])
        self.notes.setMinimumHeight(90)
        category = self._item["category"] if self._item["category"] in CATEGORIES else "Household / Other"
        self.category.setCurrentText(category)
        form.addRow("Category", self.category)
        form.addRow("Machine", self.machine)
        form.addRow("Make", self.make)
        form.addRow("Model", self.model)
        form.addRow("Serial", self.serial)
        form.addRow("Details", self.details)
        form.addRow("Room", self.room)
        form.addRow("Purchase Date", self.purchase_date)
        form.addRow("Value", self.value)
        form.addRow("Currency", self.currency)
        form.addRow("Notes", self.notes)
        body_layout.addLayout(form)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def result_item(self) -> dict:
        item = dict(self._item)
        item["category"] = self.category.currentText()
        item["machine"] = self.machine.text().strip() or "Manual"
        item["make"] = self.make.text().strip()
        item["model"] = self.model.text().strip()
        item["serial"] = stored_serial(self.serial.text())
        item["details"] = self.details.text().strip()
        item["room"] = self.room.text().strip()
        item["purchase_date"] = self.purchase_date.text().strip()
        item["value"] = parse_value(self.value.text())
        item["currency"] = self.currency.text().strip() or "£"
        item["notes"] = self.notes.toPlainText().strip()
        item["last_scanned"] = format_uk_date(item.get("last_scanned")) or uk_today()
        return blank_item(**item)


class LocalScanWorker(QThread):
    finished_ok = Signal(list)
    finished_err = Signal(str)

    def __init__(self, ask_admin: bool, demo: bool) -> None:
        super().__init__()
        self._ask_admin = ask_admin
        self._demo = demo

    def run(self) -> None:
        try:
            items = demo_local_scan_items() if self._demo else scan_machine(ask_admin=self._ask_admin)
        except Exception as exc:
            self.finished_err.emit(str(exc) or "The scan could not finish.")
            return
        self.finished_ok.emit(items)


class RemoteScanWorker(QThread):
    finished_ok = Signal(list)
    finished_err = Signal(str)

    def __init__(self, target: str, try_sudo: bool, sudo_password: str) -> None:
        super().__init__()
        self._target = target
        self._try_sudo = try_sudo
        self._sudo_password = sudo_password

    def run(self) -> None:
        try:
            items = scan_remote(self._target, try_sudo=self._try_sudo, sudo_password=self._sudo_password)
        except RemoteScanError as exc:
            self.finished_err.emit(str(exc))
            return
        except Exception:
            self.finished_err.emit(f"Could not scan {self._target}. Check SSH access and try again.")
            return
        finally:
            self._sudo_password = ""
        self.finished_ok.emit(items)


class HostProbeWorker(QThread):
    finished_ok = Signal(dict)

    def __init__(self, aliases: list[str], endpoints: dict[str, dict[str, str]]) -> None:
        super().__init__()
        self._aliases = list(aliases)
        self._endpoints = dict(endpoints)

    def run(self) -> None:
        self.finished_ok.emit(probe_ssh_config_hosts(self._aliases, self._endpoints))


class RemoteScanDialog(FittedDialog):
    def __init__(self, parent: QWidget | None = None, initial_host: str = "", *, dark: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle("Scan Remote PC")
        self.default_size = QSize(680, 320)
        self.setMinimumWidth(560)
        self._dark = dark
        if demo_mode():
            self._aliases = []
            self._endpoints = {}
            discovered = demo_discovery_devices()
            local_names = ["Living-Room-PC"]
        else:
            self._aliases = load_ssh_config_hosts()
            self._endpoints = load_ssh_config_endpoints()
            discovered = load_last_discovery()
            local_names = [socket.gethostname() or ""]
        self._discovered = discovered_scan_machines(
            discovered,
            ssh_aliases=self._aliases,
            ssh_endpoints=self._endpoints,
            local_names=local_names,
        )
        self._targets = list(self._aliases) + [target for _name, _points, target in self._discovered]
        for name, points_to, target in self._discovered:
            self._endpoints.setdefault(target, {"hostname": points_to or name, "port": "22"})
        self._preset = (initial_host or "").strip()
        self._probe_worker: HostProbeWorker | None = None
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.host = QComboBox()
        self.host.setEditable(True)
        self.host.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._fill_hosts(self._targets, reachable=None)
        line = self.host.lineEdit()
        if line is not None:
            line.setPlaceholderText("e.g. my-laptop or user@192.168.1.50")
        self.try_sudo = QCheckBox("Try sudo for motherboard serial (non-interactive)")
        self.try_sudo.setChecked(True)
        self.password_toggle = QCheckBox("Enter a remote sudo password (optional)")
        self.password_label = QLabel()
        self.password_label.setWordWrap(True)
        self.try_sudo.setMinimumHeight(32)
        self.password_toggle.setMinimumHeight(32)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setVisible(False)
        self.password_label.setVisible(False)
        form.addRow("Host / Target", self.host)
        layout.addLayout(form)
        layout.addWidget(self.try_sudo)
        layout.addWidget(self.password_toggle)
        layout.addWidget(self.password_label)
        layout.addWidget(self.password)
        buttons = QDialogButtonBox()
        self.scan_button = buttons.addButton("Scan", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.host.currentTextChanged.connect(self._refresh_password_label)
        self.password_toggle.toggled.connect(self._toggle_password)
        self._refresh_password_label(self.current_host())
        if self._targets:
            worker = HostProbeWorker(self._targets, self._endpoints)
            self._probe_worker = worker
            worker.finished_ok.connect(self._on_hosts_probed)
            worker.finished.connect(self._probe_finished)
            worker.start()

    def current_host(self) -> str:
        index = self.host.currentIndex()
        typed = self.host.currentText().strip()
        if not typed:
            return ""
        if index >= 0:
            stored = self.host.itemData(index, Qt.ItemDataRole.UserRole)
            label = self.host.itemText(index)
            alias = host_alias_from_label(label)
            if stored and typed in {label, str(stored), alias, host_alias_from_label(typed)}:
                return str(stored).strip()
        match = self.host.findText(typed)
        if match < 0:
            alias = host_alias_from_label(typed)
            for row in range(self.host.count()):
                if host_alias_from_label(self.host.itemText(row)) == alias:
                    match = row
                    break
        if match >= 0:
            stored = self.host.itemData(match, Qt.ItemDataRole.UserRole)
            if stored:
                return str(stored).strip()
        return host_alias_from_label(typed)

    def _points_to(self, target: str) -> str:
        info = self._endpoints.get(target) or {}
        hostname = str(info.get("hostname") or "").strip()
        if hostname:
            return hostname
        for name, points_to, scan_target in self._discovered:
            if scan_target == target:
                return points_to or name
        return target

    def _fill_hosts(self, aliases: list[str], reachable: dict[str, bool] | None) -> None:
        typed = self.host.currentText().strip() if self.host.count() else ""
        current = self.current_host() if self.host.count() else self._preset
        self.host.blockSignals(True)
        self.host.clear()
        palette = DARK if self._dark else LIGHT
        muted = QBrush(QColor(palette["muted"]))
        probed = reachable is not None
        for alias, online in ordered_remote_hosts(aliases, reachable):
            label = remote_host_label(
                self._display_name(alias),
                self._points_to(alias),
                online=online,
                probed=probed,
            )
            self.host.addItem(label, alias)
            if probed and not online:
                item = self.host.model().item(self.host.count() - 1)
                if item is not None:
                    item.setForeground(muted)
        preset = current or self._preset
        if preset:
            match = self.host.findData(preset)
            if match >= 0:
                self.host.setCurrentIndex(match)
            else:
                self.host.setEditText(preset)
        else:
            self.host.setCurrentIndex(-1)
            self.host.setEditText("")
            if typed and not current:
                self.host.setEditText(typed)
        self.host.blockSignals(False)

    def _display_name(self, target: str) -> str:
        if target in self._aliases:
            return target
        for name, _points_to, scan_target in self._discovered:
            if scan_target == target:
                return name
        return target

    def _on_hosts_probed(self, reachable: object) -> None:
        if not isinstance(reachable, dict):
            return
        typed = self.host.currentText().strip()
        current = self.current_host()
        self._fill_hosts(self._targets, reachable={str(key): bool(value) for key, value in reachable.items()})
        if typed and typed != current and self.host.findData(current) < 0:
            self.host.setEditText(typed)
        elif not typed:
            self.host.setCurrentIndex(-1)
            self.host.setEditText("")
        self._refresh_password_label(self.current_host())

    def _probe_finished(self) -> None:
        worker = self._probe_worker
        self._probe_worker = None
        if worker is not None:
            worker.deleteLater()

    def _refresh_password_label(self, host: str) -> None:
        shown = host_alias_from_label(host).strip() or "the selected host"
        self.password_label.setText(
            f"Remote sudo password for {shown} (optional — only needed if the host requires a sudo password)"
        )

    def _toggle_password(self, checked: bool) -> None:
        self.password_label.setVisible(checked)
        self.password.setVisible(checked)
        if not checked:
            self.password.clear()

    def _accept_if_valid(self) -> None:
        try:
            validate_ssh_target(self.current_host())
        except RemoteScanError as exc:
            QMessageBox.warning(self, "Scan Remote PC", str(exc))
            return
        self.accept()

    def result_values(self) -> tuple[str, bool, str]:
        password = self.password.text() if self.password_toggle.isChecked() else ""
        return self.current_host(), self.try_sudo.isChecked(), password

    def closeEvent(self, event) -> None:  # noqa: N802
        worker = self._probe_worker
        if worker is not None and worker.isRunning():
            worker.wait(1500)
        super().closeEvent(event)


class SettingsDialog(FittedDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        auto_backup: bool = True,
        on_auto_backup=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.default_size = QSize(960, 980)
        self.setMinimumSize(640, 560)
        self._on_auto_backup = on_auto_backup
        layout = QVBoxLayout(self)
        title = QLabel(f"{APP_NAME} v{__version__}")
        title.setFont(QFont(title.font().family(), 16, QFont.Weight.Bold))
        layout.addWidget(title)
        layout.addWidget(QLabel(COPYRIGHT_LINE))
        layout.addWidget(QLabel(LICENCE_LINE))
        about = QLabel(
            "A simple offline list: scan this computer, add household items, "
            "and export a CSV or printable report."
        )
        about.setWordWrap(True)
        about.setObjectName("muted")
        layout.addWidget(about)

        backup_label = QLabel("Backup folder")
        backup_label.setFont(QFont(backup_label.font().family(), 14, QFont.Weight.Bold))
        layout.addWidget(backup_label)
        folder_row = QHBoxLayout()
        self.backup_folder = QLabel()
        self.backup_folder.setWordWrap(True)
        self._refresh_backup_folder()
        change_btn = QPushButton("Change…")
        change_btn.clicked.connect(self._change_backup_folder)
        fit_text_widget(change_btn)
        folder_row.addWidget(self.backup_folder, 1)
        folder_row.addWidget(change_btn)
        layout.addLayout(folder_row)
        tip = QLabel(BACKUP_TIP)
        tip.setWordWrap(True)
        tip.setObjectName("muted")
        layout.addWidget(tip)
        self.auto_backup = QCheckBox("Make a backup once a day after changes")
        self.auto_backup.setChecked(auto_backup)
        self.auto_backup.toggled.connect(self._auto_backup_changed)
        layout.addWidget(self.auto_backup)

        help_label = QLabel("Help / Guide")
        help_label.setFont(QFont(help_label.font().family(), 14, QFont.Weight.Bold))
        layout.addWidget(help_label)
        self.help_view = QTextBrowser()
        self._help_diagram = QImage()
        picture = find_how_it_gathers_png()
        if picture is not None:
            loaded = QImage(str(picture))
            if not loaded.isNull():
                self._help_diagram = loaded
        self._refresh_help_guide()
        self.help_view.document().setDocumentMargin(14)
        self.help_view.setOpenExternalLinks(True)
        self.help_view.setMinimumHeight(320)
        self.help_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.help_view, 1)

        support = QLabel(f"Support / feedback: {SUPPORT_EMAIL}")
        support.setWordWrap(True)
        layout.addWidget(support)
        buttons = FlowLayout(spacing=8)
        email_btn = QPushButton("Email support")
        email_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"mailto:{SUPPORT_EMAIL}")))
        coffee_btn = QPushButton("Buy me a coffee")
        coffee_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(COFFEE_URL)))
        clear_ignored_btn = QPushButton("Clear ignored list")
        clear_ignored_btn.clicked.connect(self._clear_ignored)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        for widget in (email_btn, coffee_btn, clear_ignored_btn, close_btn):
            fit_text_widget(widget)
            buttons.addWidget(widget)
        layout.addLayout(buttons)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_help_guide()
        self.help_view.verticalScrollBar().setValue(0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_help_diagram"):
            self._refresh_help_guide()

    def _help_image_width(self) -> int:
        viewport = self.help_view.viewport().width()
        if viewport <= 0:
            return 820
        return max(280, viewport - 28)

    def _refresh_help_guide(self) -> None:
        if not self._help_diagram.isNull():
            self.help_view.document().addResource(
                QTextDocument.ResourceType.ImageResource,
                QUrl(HOW_IT_GATHERS_PNG),
                self._help_diagram,
            )
        scroll = self.help_view.verticalScrollBar().value()
        self.help_view.setHtml(help_html(self._help_image_width()))
        self.help_view.document().setDocumentMargin(14)
        self.help_view.verticalScrollBar().setValue(scroll)

    def _refresh_backup_folder(self) -> None:
        shown = backup_folder_label()
        self.backup_folder.setText(f"Backups are kept in {shown}.")

    def _change_backup_folder(self) -> None:
        chosen = choose_drive_or_folder(
            self,
            title="Where should backups be kept?",
            intro="Pick a USB stick, a cloud folder, or another folder.",
        )
        if chosen is None:
            return
        try:
            set_backup_dir(chosen)
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc) or "The backup folder could not be saved.")
            return
        self._refresh_backup_folder()

    def _auto_backup_changed(self, checked: bool) -> None:
        if self._on_auto_backup is not None:
            self._on_auto_backup(checked)

    def _clear_ignored(self) -> None:
        if not load_ignored_keys():
            QMessageBox.information(self, APP_NAME, "The ignored list is already empty.")
            return
        answer = QMessageBox.question(
            self,
            APP_NAME,
            "Show ignored network devices again next time you use Find Devices?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        clear_ignored_keys()
        QMessageBox.information(self, APP_NAME, "The ignored list is cleared.")


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        icon = apply_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(1360, 780)
        self.setMinimumSize(720, 520)
        self.items: list[dict] = []
        self.dark = True
        self.auto_backup = True
        self.demo = demo_mode()
        self._remote_worker: RemoteScanWorker | None = None
        self._local_worker: LocalScanWorker | None = None
        self._local_ask_admin = False
        self._local_cursor = False
        self._inventory_locked = False
        self._inventory_error = ""
        self._inventory_warning_shown = False
        self._load_ui_settings()
        self._load_inventory()
        if self.demo:
            self.auto_backup = False
        self._build()
        self.apply_theme()
        self.refresh_tree()

    def _load_ui_settings(self) -> None:
        data = load_json(ui_settings_path(), {"theme": "dark"})
        theme = "dark"
        auto_backup = True
        if isinstance(data, dict):
            theme = str(data.get("theme") or "dark")
            raw = data.get("auto_backup", True)
            if isinstance(raw, bool):
                auto_backup = raw
            else:
                auto_backup = str(raw).strip().casefold() not in {"0", "false", "no", "off"}
        self.dark = theme != "light"
        self.auto_backup = auto_backup

    def _ui_settings_payload(self) -> dict:
        data = load_json(ui_settings_path(), {})
        if not isinstance(data, dict):
            data = {}
        data["theme"] = "dark" if self.dark else "light"
        data["auto_backup"] = bool(self.auto_backup)
        return data

    def _save_ui_settings(self) -> None:
        atomic_write_json(ui_settings_path(), self._ui_settings_payload())

    def _load_inventory(self) -> None:
        try:
            payload = load_own_inventory()
        except InventoryReadError as exc:
            self.items = []
            self._inventory_locked = True
            self._inventory_error = str(exc) or INVENTORY_UNREADABLE_MESSAGE
            return
        loaded = items_from_document(payload)
        local_hostname = "Living-Room-PC" if self.demo else (socket.gethostname() or "")
        migrated = migrate_loaded_items(loaded, local_hostname=local_hostname)
        collapsed = dedupe_items(migrated)
        self.items = collapsed
        if collapsed != loaded:
            self.save_inventory(auto_backup=False)

    def save_inventory(self, *, auto_backup: bool = True) -> None:
        if self._inventory_locked:
            if self.isVisible():
                QMessageBox.warning(self, APP_NAME, self._inventory_error or INVENTORY_UNREADABLE_MESSAGE)
            return
        self.items = relink_parents(self.items)
        atomic_write_json(inventory_path(), inventory_document(self.items))
        if auto_backup and not self.demo:
            maybe_auto_backup(self.items, self._ui_settings_payload())

    def _warn_unreadable_inventory(self) -> None:
        if not self._inventory_locked or self._inventory_warning_shown:
            return
        self._inventory_warning_shown = True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText(self._inventory_error or INVENTORY_UNREADABLE_MESSAGE)
        restore_btn = box.addButton("Restore from a backup…", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Close", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is restore_btn:
            self.restore_or_merge()

    def _build(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        self.scan_btn = QPushButton("Scan This Machine")
        self.scan_btn.setObjectName("accent")
        self.scan_btn.clicked.connect(lambda: self.scan_this_machine())
        self.remote_btn = QPushButton("Scan Remote PC")
        self.remote_btn.clicked.connect(lambda: self.scan_remote_pc())
        self.find_btn = QPushButton("Find Devices")
        self.find_btn.clicked.connect(self.find_devices)
        self.add_btn = QPushButton("Add Item")
        self.add_btn.clicked.connect(lambda: self.add_item())
        self.edit_btn = QPushButton("Edit Item")
        self.edit_btn.clicked.connect(self.edit_selected)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self.delete_selected)
        self.collect_btn = QToolButton()
        self.collect_btn.setText("Collect && Backup ▾")
        self.collect_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.collect_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        collect_menu = QMenu(self.collect_btn)
        self.prepare_collector_action = collect_menu.addAction("Prepare Collector Folder…")
        self.prepare_collector_action.triggered.connect(self.prepare_collector)
        self.import_folder_action = collect_menu.addAction("Import from Folder…")
        self.import_folder_action.triggered.connect(self.import_from_folder)
        collect_menu.addSeparator()
        self.backup_action = collect_menu.addAction("Back Up My List…")
        self.backup_action.triggered.connect(self.backup_my_list)
        self.restore_action = collect_menu.addAction("Restore or Merge a Saved List…")
        self.restore_action.triggered.connect(self.restore_or_merge)
        self.import_action = self.restore_action
        self.collect_btn.setMenu(collect_menu)
        self.export_btn = QToolButton()
        self.export_btn.setText("Export ▾")
        self.export_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.export_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        export_menu = QMenu(self.export_btn)
        self.csv_action = export_menu.addAction("CSV")
        self.csv_action.triggered.connect(self.export_csv_dialog)
        self.pdf_action = export_menu.addAction("PDF")
        self.pdf_action.triggered.connect(self.export_pdf_dialog)
        self.html_action = export_menu.addAction("HTML")
        self.html_action.triggered.connect(self.export_html_dialog)
        self.export_btn.setMenu(export_menu)
        self.settings_btn = QPushButton("Settings")
        self.settings_btn.clicked.connect(self.open_settings)
        self.theme_btn = QPushButton("Light/Dark")
        self.theme_btn.clicked.connect(self.toggle_theme)
        self.toolbar = QWidget()
        toolbar_layout = QVBoxLayout(self.toolbar)
        toolbar_layout.setContentsMargins(0, 0, 0, 0)
        toolbar_layout.setSpacing(8)
        action_row = FlowLayout(spacing=8)
        side_row = QHBoxLayout()
        for widget in (
            self.scan_btn,
            self.remote_btn,
            self.find_btn,
            self.add_btn,
            self.edit_btn,
            self.delete_btn,
            self.collect_btn,
            self.export_btn,
        ):
            fit_text_widget(widget)
            action_row.addWidget(widget)
        side_row.addStretch(1)
        for widget in (self.settings_btn, self.theme_btn):
            fit_text_widget(widget)
            side_row.addWidget(widget)
        toolbar_layout.addLayout(action_row)
        toolbar_layout.addLayout(side_row)
        layout.addWidget(self.toolbar)
        self.serial_bar = QWidget()
        serial_row = QHBoxLayout(self.serial_bar)
        serial_row.setContentsMargins(0, 0, 0, 0)
        self.serial_hint = QLabel(SERIAL_HINT)
        self.serial_hint.setObjectName("muted")
        self.serial_hint.setWordWrap(True)
        self.unlock_btn = QPushButton("Read && Add Serial Number")
        self.unlock_btn.setObjectName("accent")
        self.unlock_btn.setToolTip("Needs your password to read serial numbers")
        self.unlock_btn.clicked.connect(self.unlock_serials)
        fit_text_widget(self.unlock_btn)
        serial_row.addWidget(self.serial_hint, 1)
        serial_row.addWidget(self.unlock_btn)
        self.serial_bar.setVisible(False)
        layout.addWidget(self.serial_bar)

        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search items…")
        self.search.textChanged.connect(self.refresh_tree)
        self.category_filter = QComboBox()
        self.category_filter.addItem("All categories")
        self.category_filter.addItems(CATEGORIES)
        self.category_filter.currentTextChanged.connect(self.refresh_tree)
        fit_combo(self.category_filter)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.category_filter)
        layout.addLayout(filters)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(len(TABLE_COLUMNS))
        self.tree.setHeaderLabels([label for _key, label in TABLE_COLUMNS])
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(False)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree.itemDoubleClicked.connect(self._tree_double_clicked)
        header = self.tree.header()
        configure_tree_header(header)
        for index, width in enumerate(COLUMN_WIDTHS):
            self.tree.setColumnWidth(index, width)
        layout.addWidget(self.tree, 1)

        self.summary = QLabel()
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

    def apply_theme(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(stylesheet(self.dark))
        self._fit_toolbar()

    def _fit_toolbar(self) -> None:
        for widget in (
            self.scan_btn,
            self.remote_btn,
            self.find_btn,
            self.add_btn,
            self.edit_btn,
            self.delete_btn,
            self.collect_btn,
            self.export_btn,
            self.settings_btn,
            self.theme_btn,
            self.unlock_btn,
        ):
            fit_text_widget(widget)
        fit_combo(self.category_filter)
        fit_dialog_contents(self)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_toolbar()
        self._warn_unreadable_inventory()

    def toggle_theme(self) -> None:
        self.dark = not self.dark
        self.apply_theme()
        self._save_ui_settings()
        self.refresh_tree()

    def _item_matches(self, item: dict, query: str, category: str) -> bool:
        if category != "All categories" and item.get("category") != category:
            return False
        haystack = " ".join(str(item.get(key) or "") for key, _label in TABLE_COLUMNS).casefold()
        if query and query not in haystack:
            return False
        return True

    def _row_texts(self, item: dict) -> list[str]:
        texts = []
        for key, _label in TABLE_COLUMNS:
            if key == "value":
                amount = parse_value(item.get("value"))
                texts.append("" if amount is None else format_money(amount, item.get("currency") or "£"))
            elif key == "last_scanned":
                texts.append(format_uk_date(item.get("last_scanned")) or format_uk_date(item.get("last_seen")))
            elif key == "serial":
                serial = stored_serial(item.get("serial"))
                if not serial and item.get("category") == "PC / Laptop":
                    texts.append(SERIAL_HINT)
                else:
                    texts.append(serial)
            else:
                texts.append("" if item.get(key) is None else str(item.get(key)))
        return texts

    def _style_row(self, row: QTreeWidgetItem, internal: bool) -> None:
        palette = DARK if self.dark else LIGHT
        font = QFont()
        if internal:
            font.setPointSize(12)
            colour = QColor(palette["muted"])
        else:
            font.setPointSize(14)
            font.setBold(True)
            colour = QColor(palette["text"])
        brush = QBrush(colour)
        for column in range(len(TABLE_COLUMNS)):
            row.setFont(column, font)
            row.setForeground(column, brush)
        serial_column = next(index for index, (key, _label) in enumerate(TABLE_COLUMNS) if key == "serial")
        if row.text(serial_column) == SERIAL_HINT:
            hint_font = QFont(font)
            hint_font.setItalic(True)
            hint_font.setBold(False)
            row.setFont(serial_column, hint_font)
            row.setForeground(serial_column, QBrush(QColor(palette["muted"])))
        row.setSizeHint(0, row.sizeHint(0))

    def refresh_tree(self) -> None:
        query = self.search.text().strip().casefold()
        category = self.category_filter.currentText()
        self.tree.clear()
        for parent, kids in tree_groups(self.items):
            parent_match = self._item_matches(parent, query, category)
            matching_kids = [child for child in kids if self._item_matches(child, query, category)]
            if not parent_match and not matching_kids:
                continue
            parent_row = QTreeWidgetItem(self._row_texts(parent))
            parent_row.setData(0, Qt.ItemDataRole.UserRole, parent.get("id"))
            self._style_row(parent_row, internal=False)
            self.tree.addTopLevelItem(parent_row)
            if query or category != "All categories":
                show_kids = matching_kids if matching_kids else (kids if parent_match else [])
            else:
                show_kids = kids
            for child in show_kids:
                child_row = QTreeWidgetItem(self._row_texts(child))
                child_row.setData(0, Qt.ItemDataRole.UserRole, child.get("id"))
                self._style_row(child_row, internal=True)
                parent_row.addChild(child_row)
            parent_row.setExpanded(True)
        primary, internal = summary_counts(self.items)
        amount, currency = total_value(self.items)
        noun = "item" if primary == 1 else "items"
        parts = "internal part" if internal == 1 else "internal parts"
        self.summary.setText(
            f"{primary} {noun} ({internal} {parts}) · Total value: {format_money(amount, currency)}"
        )
        self._refresh_serial_offer()

    def _tree_double_clicked(self, _item: QTreeWidgetItem, _column: int) -> None:
        self.edit_selected()

    def selected_item(self) -> dict | None:
        row = self.tree.currentItem()
        if row is None:
            return None
        item_id = row.data(0, Qt.ItemDataRole.UserRole)
        for item in self.items:
            if item.get("id") == item_id:
                return item
        return None

    def _local_pc_needs_serial(self) -> bool:
        host = ("Living-Room-PC" if self.demo else (socket.gethostname() or "")).casefold()
        for item in self.items:
            if item.get("category") != "PC / Laptop":
                continue
            machine = str(item.get("machine") or "").casefold()
            if host and machine != host:
                continue
            if not stored_serial(item.get("serial")):
                return True
        return False

    def _refresh_serial_offer(self) -> None:
        needed = self._local_pc_needs_serial()
        self.serial_bar.setVisible(needed)

    def scan_this_machine(self, ask_admin: bool = False) -> None:
        if self._local_worker is not None and self._local_worker.isRunning():
            return
        if self._remote_worker is not None and self._remote_worker.isRunning():
            return
        self._local_ask_admin = bool(ask_admin)
        self._set_scan_busy(True, "Scanning this machine…")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._local_cursor = True
        worker = LocalScanWorker(ask_admin, self.demo)
        self._local_worker = worker
        worker.finished_ok.connect(self._local_scan_ok)
        worker.finished_err.connect(self._local_scan_failed)
        worker.finished.connect(self._local_worker_finished)
        worker.start()

    def _restore_local_cursor(self) -> None:
        if self._local_cursor:
            QApplication.restoreOverrideCursor()
            self._local_cursor = False

    def _local_scan_ok(self, scanned: list) -> None:
        self._restore_local_cursor()
        self.items = merge_items(self.items, scanned)
        self.save_inventory()
        self.refresh_tree()
        ask_admin = self._local_ask_admin
        if ask_admin and self._local_pc_needs_serial():
            reason = last_admin_serial_error() or (
                "The PC serial was not read. Everything else from this scan was saved."
            )
            QMessageBox.warning(self, APP_NAME, reason)
            return
        extra = ""
        if self._local_pc_needs_serial():
            extra = (
                "\n\nThe PC serial was not read. "
                "Use Read & Add Serial Number if you want to add it. "
                "Everything else from this scan was saved."
            )
        QMessageBox.information(
            self,
            APP_NAME,
            f"Scan finished. {len(scanned)} hardware items found on this machine.{extra}",
        )

    def _local_scan_failed(self, message: str) -> None:
        self._restore_local_cursor()
        QMessageBox.warning(self, APP_NAME, f"The scan could not finish.\n\n{message}")

    def _local_worker_finished(self) -> None:
        worker = self.sender()
        current = self._local_worker
        if worker is not None and current is not None and worker is not current:
            worker.deleteLater()
            return
        self._restore_local_cursor()
        self._local_worker = None
        if current is not None:
            current.deleteLater()
        elif worker is not None:
            worker.deleteLater()
        self._set_scan_busy(False)

    def unlock_serials(self) -> None:
        QMessageBox.information(self, APP_NAME, PASSWORD_PROMPT_MESSAGE)
        self.scan_this_machine(ask_admin=True)

    def _set_scan_busy(self, busy: bool, status: str = "") -> None:
        self.scan_btn.setEnabled(not busy)
        self.remote_btn.setEnabled(not busy)
        self.find_btn.setEnabled(not busy)
        self.collect_btn.setEnabled(not busy)
        self.export_btn.setEnabled(not busy)
        if busy and status:
            self.summary.setText(status)
        elif not busy:
            self.refresh_tree()

    def scan_remote_pc(self, preset: str = "") -> None:
        if self._remote_worker is not None and self._remote_worker.isRunning():
            return
        if self._local_worker is not None and self._local_worker.isRunning():
            return
        dialog = RemoteScanDialog(self, initial_host=preset, dark=self.dark)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        target, try_sudo, password = dialog.result_values()
        dialog.password.clear()
        self._start_remote_scan(target, try_sudo, password)

    def _start_remote_scan(self, target: str, try_sudo: bool, password: str) -> None:
        if self._remote_worker is not None and self._remote_worker.isRunning():
            return
        if self._local_worker is not None and self._local_worker.isRunning():
            return
        self._set_scan_busy(True, f"Scanning {target}…")
        worker = RemoteScanWorker(target, try_sudo, password)
        self._remote_worker = worker
        used_password = bool(password)
        worker.finished_ok.connect(
            lambda items, host=target, had_password=used_password: self._remote_scan_ok(host, items, had_password)
        )
        worker.finished_err.connect(self._remote_scan_failed)
        worker.finished.connect(self._remote_worker_finished)
        worker.start()
        password = ""

    def find_devices(self) -> None:
        dialog = DiscoveryDialog(
            self,
            self.items,
            dark=self.dark,
            demo_devices=demo_discovery_devices() if self.demo else None,
        )
        dialog.deep_scan_requested.connect(self._deep_scan_from_discovery)
        dialog.add_item_requested.connect(self._add_discovered_item)
        dialog.add_items_requested.connect(self._add_discovered_items)
        self._discovery_dialog = dialog
        dialog.exec()
        self._discovery_dialog = None
        self.refresh_tree()

    def _refresh_after_inventory_change(self) -> None:
        self.refresh_tree()
        dialog = getattr(self, "_discovery_dialog", None)
        if dialog is not None:
            dialog.refresh_inventory(self.items)

    def _deep_scan_from_discovery(self, target: str) -> None:
        self.scan_remote_pc(preset=target)
        self._refresh_after_inventory_change()

    def _add_discovered_item(self, preset: dict) -> None:
        self.add_item(preset)
        self._refresh_after_inventory_change()

    def _add_discovered_items(self, presets: list) -> None:
        added = 0
        for preset in presets:
            if not isinstance(preset, dict):
                continue
            item = blank_item(**preset)
            item["placement"] = "primary"
            item["machine"] = item.get("machine") or "Manual"
            item["source"] = SOURCE_NETWORK
            self.items.append(item)
            added += 1
        if not added:
            return
        self.save_inventory()
        self._refresh_after_inventory_change()
        noun = "item" if added == 1 else "items"
        QMessageBox.information(self, APP_NAME, f"Added {added} {noun} from the network list.")

    def _remote_worker_finished(self) -> None:
        worker = self.sender()
        current = self._remote_worker
        if worker is not None and current is not None and worker is not current:
            worker.deleteLater()
            return
        self._remote_worker = None
        if current is not None:
            current.deleteLater()
        elif worker is not None:
            worker.deleteLater()
        if not self.scan_btn.isEnabled():
            self._set_scan_busy(False)

    def _prompt_parent(self) -> QWidget:
        dialog = getattr(self, "_discovery_dialog", None)
        return dialog if dialog is not None else self

    def _ask_remote_sudo_password(self, host: str) -> str:
        parent = self._prompt_parent()
        answer = QMessageBox.question(parent, APP_NAME, REMOTE_SERIAL_PROMPT)
        if answer != QMessageBox.StandardButton.Yes:
            return ""
        password, ok = QInputDialog.getText(
            parent,
            APP_NAME,
            f"Password for {host}",
            QLineEdit.EchoMode.Password,
        )
        if not ok:
            return ""
        return password

    def _remote_scan_ok(self, host: str, scanned: list, used_password: bool = False) -> None:
        self.items = merge_items(self.items, scanned)
        self.save_inventory()
        self._set_scan_busy(False)
        self._refresh_after_inventory_change()
        needs_admin = any(
            item.get("category") == "PC / Laptop" and not stored_serial(item.get("serial"))
            for item in scanned
        )
        if needs_admin and not used_password:
            password = self._ask_remote_sudo_password(host)
            if password:
                self._start_remote_scan(host, True, password)
                password = ""
                return
        extra = ""
        if needs_admin:
            extra = "\n\nThe remote PC serial was not read. Everything else from this scan was saved."
        QMessageBox.information(
            self._prompt_parent(),
            APP_NAME,
            f"Remote scan of {host} finished. {len(scanned)} hardware items found.{extra}",
        )

    def _remote_scan_failed(self, message: str) -> None:
        self._set_scan_busy(False)
        QMessageBox.warning(self, APP_NAME, message)

    def add_item(self, preset: dict | None = None) -> None:
        dialog = ItemDialog(self, preset, editing=False)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        item = dialog.result_item()
        item["placement"] = "primary"
        item["machine"] = item.get("machine") or "Manual"
        source = ""
        if isinstance(preset, dict):
            source = str(preset.get("source") or "")
        item["source"] = source or SOURCE_MANUAL
        if item["source"] not in {SOURCE_MANUAL, SOURCE_NETWORK}:
            item["source"] = SOURCE_MANUAL
        self.items.append(item)
        self.save_inventory()
        self._refresh_after_inventory_change()

    def edit_selected(self) -> None:
        item = self.selected_item()
        if item is None:
            QMessageBox.information(self, APP_NAME, "Select a row to edit.")
            return
        dialog = ItemDialog(self, item, editing=True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        updated = dialog.result_item()
        updated["id"] = item["id"]
        updated["placement"] = item.get("placement")
        updated["parent_id"] = item.get("parent_id")
        for index, existing in enumerate(self.items):
            if existing.get("id") == item["id"]:
                self.items[index] = updated
                break
        self.save_inventory()
        self.refresh_tree()

    def delete_selected(self) -> None:
        item = self.selected_item()
        if item is None:
            QMessageBox.information(self, APP_NAME, "Select a row to delete.")
            return
        kids = child_items(self.items, item.get("id") or "")
        attached = attached_devices(self.items, item) if item.get("category") == "PC / Laptop" else []
        label = " ".join(
            part for part in (item.get("make"), item.get("model"), stored_serial(item.get("serial"))) if part
        )
        remove_ids = {item.get("id")}
        if item.get("category") == "PC / Laptop" and attached:
            box = QMessageBox(self)
            box.setWindowTitle(APP_NAME)
            box.setText("Also delete its attached devices (monitors, USB drives)?")
            box.setInformativeText(label or item.get("category") or "")
            yes_btn = box.addButton("Yes", QMessageBox.ButtonRole.YesRole)
            no_btn = box.addButton("No", QMessageBox.ButtonRole.NoRole)
            box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is yes_btn:
                remove_ids.update(device.get("id") for device in attached)
            elif clicked is no_btn:
                remove_ids.update(child.get("id") for child in kids)
            else:
                return
        else:
            extra = ""
            if kids:
                extra = (
                    f"\n\nThis PC has {len(kids)} internal part{'s' if len(kids) != 1 else ''}. "
                    "Deleting it will also remove those configuration lines."
                )
            answer = QMessageBox.question(
                self,
                APP_NAME,
                f"Delete this item?\n\n{label or item.get('category')}{extra}",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            remove_ids.update(child.get("id") for child in kids)
        self.items = [existing for existing in self.items if existing.get("id") not in remove_ids]
        self.save_inventory()
        self.refresh_tree()

    def export_csv_dialog(self) -> None:
        path, _filter = QFileDialog.getSaveFileName(
            self,
            "Export CSV",
            str(Path.home() / "hardware-audit.csv"),
            "CSV files (*.csv)",
        )
        if not path:
            return
        export_csv(Path(path), self.items)
        QMessageBox.information(self, APP_NAME, f"CSV saved to:\n{path}")

    def export_pdf_dialog(self) -> None:
        machines = inventory_machine_names(self.items)
        dialog = ExportPdfDialog(
            self,
            machines=machines,
            selected_machine=machine_name_for_item(self.selected_item()),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        title = None
        filename = pdf_filename()
        items = self.items
        if not dialog.whole_list():
            machine = dialog.chosen_machine()
            if not machine:
                QMessageBox.information(self, APP_NAME, "Pick a machine to print.")
                return
            items = items_for_machine(self.items, machine)
            title = pdf_report_title(machine)
            filename = pdf_filename(machine)
        path, _filter = QFileDialog.getSaveFileName(
            self,
            "Export PDF",
            str(Path.home() / filename),
            "PDF files (*.pdf)",
        )
        if not path:
            return
        export_pdf(Path(path), items, title=title)
        QMessageBox.information(self, APP_NAME, f"PDF saved to:\n{path}")

    def export_html_dialog(self) -> None:
        path, _filter = QFileDialog.getSaveFileName(
            self,
            "Export HTML",
            str(Path.home() / "hardware-audit.html"),
            "HTML files (*.html)",
        )
        if not path:
            return
        export_html(Path(path), self.items)
        QMessageBox.information(self, APP_NAME, f"HTML saved to:\n{path}")

    def backup_my_list(self) -> None:
        dialog = BackupDestinationDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        folder = dialog.chosen_folder()
        if folder is None:
            return
        try:
            written = backup_list(self.items, folder, auto=False)
        except Exception as exc:
            QMessageBox.warning(self, APP_NAME, f"The backup could not be saved.\n\n{exc}")
            return
        if path_is_on_removable_drive(folder):
            flush_saved_path(written)
            show_saved_eject_dialog(
                self,
                APP_NAME,
                written,
                safe_message=SAFE_TO_UNPLUG_BACKUP,
                extra_text=f"Backup saved to:\n{written}",
            )
            return
        QMessageBox.information(self, APP_NAME, f"Backup saved to:\n{written}")

    def restore_or_merge(self) -> None:
        dialog = RestoreBackupDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        path = dialog.chosen_path()
        action = dialog.chosen_action()
        if path is None or not action:
            return
        try:
            incoming = items_from_backup(path)
        except BackupError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))
            return
        if not incoming:
            QMessageBox.warning(self, APP_NAME, "That file did not contain any inventory items.")
            return
        if action == "replace":
            answer = QMessageBox.question(
                self,
                APP_NAME,
                "Replace the current list with this saved list? A safety backup will be made first.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                if self._inventory_locked:
                    damaged = inventory_path()
                    if damaged.exists() or damaged.is_symlink():
                        stamp = damaged.with_name(f"inventory-unreadable-{damaged.stat().st_mtime_ns}.json")
                        damaged.replace(stamp)
                self.items = restore_replace(path, self.items)
            except Exception as exc:
                QMessageBox.warning(self, APP_NAME, f"The list could not be restored.\n\n{exc}")
                return
            self._inventory_locked = False
            self._inventory_error = ""
            self.save_inventory()
            self.refresh_tree()
            QMessageBox.information(self, APP_NAME, "The saved list is now in use.")
            return
        before = len(self.items)
        try:
            self.items = restore_merge(path, self.items)
        except Exception as exc:
            QMessageBox.warning(self, APP_NAME, f"The list could not be merged.\n\n{exc}")
            return
        self._inventory_locked = False
        self._inventory_error = ""
        self.save_inventory()
        self.refresh_tree()
        added = len(self.items) - before
        QMessageBox.information(
            self,
            APP_NAME,
            f"Merged {len(incoming)} items from the saved list. {added} new rows added; matching serials were updated.",
        )

    def import_merge(self) -> None:
        self.restore_or_merge()

    def import_from_folder(self) -> None:
        chosen = choose_drive_or_folder(self, title=IMPORT_WINDOW_TITLE)
        if chosen is None:
            return
        folder = collector_import_folder(chosen)
        found = find_collector_files(folder)
        if not found:
            QMessageBox.information(
                self,
                APP_NAME,
                "No collector files were found in that folder. Look in the collector folder or its scans folder.",
            )
            return
        dialog = ImportFolderDialog(self, found)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = dialog.selected_files()
        if not selected:
            QMessageBox.information(self, APP_NAME, "No collector files were ticked.")
            return
        imported = 0
        errors: list[str] = []
        incoming_all: list[dict] = []
        for row in selected:
            if not row.get("ok"):
                errors.append(row.get("error") or f"Could not read {Path(row['path']).name}.")
                continue
            incoming_all.extend(row.get("items") or [])
            imported += 1
        if not incoming_all:
            QMessageBox.warning(
                self,
                APP_NAME,
                errors[0] if errors else "Those collector files could not be imported.",
            )
            return
        before = len(self.items)
        self.items = merge_items(self.items, incoming_all)
        self.save_inventory()
        self.refresh_tree()
        added = len(self.items) - before
        extra = ""
        if errors:
            extra = "\n\nSome files were skipped:\n" + "\n".join(errors)
        QMessageBox.information(
            self,
            APP_NAME,
            f"Imported {imported} collector file{'s' if imported != 1 else ''}. "
            f"{added} new rows added; matching machines were updated.{extra}",
        )

    def prepare_collector(self) -> None:
        dest = choose_drive_or_folder(self, title=WINDOW_TITLE)
        if dest is None:
            return
        if folder_is_fat32(dest):
            self._offer_fat32_usb_guide()
            return
        try:
            prepare_collector_folder(dest)
        except CollectorFormatError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))
            return
        removable = path_is_on_removable_drive(dest)
        if removable:
            flush_saved_path(dest)
            message = PREPARE_STICK_READY_MESSAGE
        else:
            message = PREPARE_FOLDER_READY_MESSAGE
        if folder_may_need_execute_permission(dest, dest / COLLECTOR_APPIMAGE_NAME):
            message += f"\n\n{USB_EXECUTE_HINT}"
        if removable:
            show_saved_eject_dialog(
                self,
                APP_NAME,
                dest,
                safe_message=SAFE_TO_UNPLUG_OTHER,
                extra_text=message,
            )
            return
        QMessageBox.information(self, APP_NAME, message)

    def _offer_fat32_usb_guide(self) -> None:
        answer = QMessageBox.question(
            self,
            APP_NAME,
            FAT32_CANNOT_RUN_MESSAGE,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            pdf_path = save_guide_pdf_to_downloads()
        except UsbStickGuideError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))
            return
        open_guide_pdf(pdf_path)
        QMessageBox.information(
            self,
            APP_NAME,
            GUIDE_SAVED_MESSAGE.format(name=pdf_path.name),
        )

    def _set_auto_backup(self, enabled: bool) -> None:
        self.auto_backup = bool(enabled)
        self._save_ui_settings()

    def open_settings(self) -> None:
        SettingsDialog(self, auto_backup=self.auto_backup, on_auto_backup=self._set_auto_backup).exec()


class ExportPdfDialog(FittedDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        machines: list[str] | None = None,
        selected_machine: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export PDF")
        self.default_size = QSize(620, 320)
        self.setMinimumWidth(520)
        self._machines = list(machines or [])
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Choose whether to print the whole list, or one machine with its "
            "internal parts and attached devices."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.whole_radio = QRadioButton("Whole list")
        self.machine_radio = QRadioButton("Just this machine")
        self.whole_radio.setChecked(True)
        fit_text_widget(self.whole_radio)
        fit_text_widget(self.machine_radio)
        layout.addWidget(self.whole_radio)
        layout.addWidget(self.machine_radio)
        machine_row = QHBoxLayout()
        self.machine_label = QLabel("Machine")
        self.machine_combo = QComboBox()
        self.machine_combo.addItems(self._machines)
        self._select_machine(selected_machine)
        fit_combo(self.machine_combo)
        machine_row.addWidget(self.machine_label)
        machine_row.addWidget(self.machine_combo, 1)
        layout.addLayout(machine_row)
        if not self._machines:
            self.machine_radio.setEnabled(False)
        self.whole_radio.toggled.connect(self._sync_machine_choice)
        self.machine_radio.toggled.connect(self._sync_machine_choice)
        self._sync_machine_choice()
        buttons = QDialogButtonBox()
        buttons.addButton("Continue", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def whole_list(self) -> bool:
        return self.whole_radio.isChecked() or not self._machines

    def chosen_machine(self) -> str:
        return self.machine_combo.currentText().strip()

    def _select_machine(self, selected_machine: str) -> None:
        wanted = (selected_machine or "").strip()
        if not wanted:
            return
        index = self.machine_combo.findText(wanted, Qt.MatchFlag.MatchFixedString)
        if index < 0:
            for row in range(self.machine_combo.count()):
                if self.machine_combo.itemText(row).casefold() == wanted.casefold():
                    index = row
                    break
        if index >= 0:
            self.machine_combo.setCurrentIndex(index)

    def _sync_machine_choice(self) -> None:
        enabled = self.machine_radio.isChecked() and bool(self._machines)
        self.machine_label.setEnabled(enabled)
        self.machine_combo.setEnabled(enabled)


class BackupDestinationDialog(FittedDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Back Up My List")
        self.default_size = QSize(620, 280)
        self.setMinimumWidth(520)
        self._folder: Path | None = configured_backup_dir()
        layout = QVBoxLayout(self)
        intro = QLabel(
            "This saves the list and a PDF. "
            f"The usual folder is {backup_folder_label()}."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.folder_label = QLabel(f"Save to {backup_folder_label(self._folder)}.")
        self.folder_label.setWordWrap(True)
        layout.addWidget(self.folder_label)
        other = QPushButton("Choose another drive or folder…")
        other.clicked.connect(self._choose_other)
        fit_text_widget(other)
        layout.addWidget(other, 0, Qt.AlignmentFlag.AlignLeft)
        buttons = QDialogButtonBox()
        buttons.addButton("Back Up", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen_folder(self) -> Path | None:
        return self._folder

    def _choose_other(self) -> None:
        chosen = choose_drive_or_folder(
            self,
            title="Where should this backup be saved?",
            intro="Pick a USB stick, a cloud folder, or another folder.",
        )
        if chosen is None:
            return
        self._folder = chosen
        self.folder_label.setText(f"Save to {backup_folder_label(self._folder)}.")


class RestoreBackupDialog(FittedDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Restore or Merge a Saved List")
        self.default_size = QSize(760, 520)
        self.setMinimumSize(640, 460)
        self._folder = configured_backup_dir()
        self._path: Path | None = None
        self._action = ""
        layout = QVBoxLayout(self)
        self.intro = QLabel()
        self.intro.setWordWrap(True)
        layout.addWidget(self.intro)
        self.list = QListWidget()
        self.list.itemSelectionChanged.connect(self._sync_buttons)
        self.list.itemDoubleClicked.connect(lambda _item: self._choose_merge())
        layout.addWidget(self.list, 1)
        actions = FlowLayout(spacing=8)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        other_btn = QPushButton("Look on a USB stick or cloud folder…")
        other_btn.clicked.connect(self._choose_other_folder)
        file_btn = QPushButton("Choose a file…")
        file_btn.clicked.connect(self._choose_file)
        for widget in (refresh_btn, other_btn, file_btn):
            fit_text_widget(widget)
            actions.addWidget(widget)
        layout.addLayout(actions)
        buttons = QDialogButtonBox()
        self.replace_btn = buttons.addButton("Replace my list", QDialogButtonBox.ButtonRole.AcceptRole)
        self.merge_btn = buttons.addButton("Merge into my list", QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        self.replace_btn.clicked.connect(self._choose_replace)
        self.merge_btn.clicked.connect(self._choose_merge)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh()

    def chosen_path(self) -> Path | None:
        return self._path

    def chosen_action(self) -> str:
        return self._action

    def refresh(self) -> None:
        self.intro.setText(
            f"Saved lists in {backup_folder_label(self._folder)}. "
            "Pick one, then replace the current list or merge it in."
        )
        self.list.clear()
        for entry in list_backups(self._folder):
            item = QListWidgetItem(entry.label)
            item.setData(Qt.ItemDataRole.UserRole, str(entry.path))
            self.list.addItem(item)
        if self.list.count() == 1:
            self.list.setCurrentRow(0)
        self._sync_buttons()

    def _current_path(self) -> Path | None:
        item = self.list.currentItem()
        if item is None:
            return None
        raw = item.data(Qt.ItemDataRole.UserRole)
        if not raw:
            return None
        return Path(str(raw))

    def _sync_buttons(self) -> None:
        enabled = self._current_path() is not None
        self.replace_btn.setEnabled(enabled)
        self.merge_btn.setEnabled(enabled)

    def _choose_other_folder(self) -> None:
        chosen = choose_drive_or_folder(
            self,
            title="Where is the saved list?",
            intro="Pick a USB stick, a cloud folder, or another folder.",
        )
        if chosen is None:
            return
        self._folder = chosen
        self.refresh()

    def _choose_file(self) -> None:
        start = str(self._folder if self._folder.exists() else Path.home())
        path, _filter = QFileDialog.getOpenFileName(
            self,
            "Choose a saved list",
            start,
            "Saved lists (*.zip *.json)",
        )
        if not path:
            return
        self._path = Path(path)
        self._action = "merge"
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setText("Replace the current list, or merge this saved list into it?")
        replace_btn = box.addButton("Replace my list", QMessageBox.ButtonRole.YesRole)
        merge_btn = box.addButton("Merge into my list", QMessageBox.ButtonRole.NoRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is replace_btn:
            self._action = "replace"
        elif clicked is merge_btn:
            self._action = "merge"
        else:
            self._path = None
            self._action = ""
            return
        self.accept()

    def _choose_replace(self) -> None:
        path = self._current_path()
        if path is None:
            return
        self._path = path
        self._action = "replace"
        self.accept()

    def _choose_merge(self) -> None:
        path = self._current_path()
        if path is None:
            return
        self._path = path
        self._action = "merge"
        self.accept()


class ImportFolderDialog(FittedDialog):
    def __init__(self, parent: QWidget | None, rows: list[dict]) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import from Folder")
        self.default_size = QSize(720, 480)
        self.setMinimumSize(640, 420)
        self._rows = rows
        layout = QVBoxLayout(self)
        intro = QLabel("Tick the collector files to import. The same computer collected again will update the existing rows.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.list = QListWidget()
        for row in rows:
            name = row.get("hostname") or Path(row["path"]).stem
            date = row.get("collected_label") or "unknown date"
            if row.get("ok"):
                label = f"{name}  ·  {date}  ·  {row.get('item_count', 0)} items"
            else:
                label = f"{name}  ·  could not be read"
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if row.get("ok") else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, row)
            if not row.get("ok"):
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.list.addItem(item)
        layout.addWidget(self.list, 1)
        buttons = QDialogButtonBox()
        buttons.addButton("Import", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_files(self) -> list[dict]:
        chosen: list[dict] = []
        for index in range(self.list.count()):
            item = self.list.item(index)
            if item is None:
                continue
            if item.checkState() == Qt.CheckState.Checked:
                row = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(row, dict):
                    chosen.append(row)
        return chosen
