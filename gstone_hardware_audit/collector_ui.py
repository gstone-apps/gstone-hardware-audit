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

"""Friendly Linux collector window."""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gstone_hardware_audit import APP_NAME, __version__
from gstone_hardware_audit.collector_format import (
    CollectorFormatError,
    build_collector_document,
    collect_linux_items,
    collector_save_path,
    default_scans_dir,
    next_available_path,
    save_collector_document,
)
from gstone_hardware_audit.icons import apply_app_icon
from gstone_hardware_audit.inventory import SERIAL_HINT, tree_groups
from gstone_hardware_audit.storage import atomic_write_json, load_json, ui_settings_path
from gstone_hardware_audit.layout import fit_text_widget, install_dialog_polish
from gstone_hardware_audit.messages import show_collector_close_eject_dialog
from gstone_hardware_audit.theme import stylesheet
from gstone_hardware_audit.usb_eject import (
    flush_saved_path,
    path_is_on_removable_drive,
)

MIN_COLLECT_MS = 2500
COLLECTOR_TITLE = f"{APP_NAME} Collector"


class CollectWorker(QThread):
    finished_ok = Signal(list)
    finished_err = Signal(str)

    def __init__(self, scan_fn: Callable[[bool], list[dict[str, Any]]], ask_admin: bool) -> None:
        super().__init__()
        self._scan_fn = scan_fn
        self._ask_admin = ask_admin

    def run(self) -> None:
        try:
            items = self._scan_fn(self._ask_admin)
        except Exception:
            self.finished_err.emit("The collector could not read this computer. Try again.")
            return
        self.finished_ok.emit(items)


class CollectorWindow(QMainWindow):
    def __init__(
        self,
        *,
        collector_root: Path | None = None,
        scans_dir: Path | None = None,
        min_collect_ms: int = MIN_COLLECT_MS,
        scan_fn: Callable[[bool], list[dict[str, Any]]] | None = None,
        hostname: str | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle(COLLECTOR_TITLE)
        icon = apply_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(980, 740)
        self.setMinimumSize(720, 560)
        self.hostname = hostname or socket.gethostname() or "this-machine"
        self.scans_dir = Path(scans_dir) if scans_dir is not None else default_scans_dir(collector_root)
        self.min_collect_ms = max(0, int(min_collect_ms))
        self.scan_fn = scan_fn or collect_linux_items
        self.items: list[dict[str, Any]] = []
        self.dark = True
        self.saved_path: Path | None = None
        self._worker: CollectWorker | None = None
        self._collect_started_ms = 0
        self._pending_items: list[dict[str, Any]] | None = None
        self._pending_error = ""
        self._last_ask_admin = False
        self._load_theme()
        self._build()
        self.apply_theme()
        QTimer.singleShot(0, self.start_collection)

    def _load_theme(self) -> None:
        data = load_json(ui_settings_path(), {"theme": "dark"})
        theme = "dark"
        if isinstance(data, dict):
            theme = str(data.get("theme") or "dark")
        self.dark = theme != "light"

    def _save_theme(self) -> None:
        atomic_write_json(ui_settings_path(), {"theme": "dark" if self.dark else "light"})

    def apply_theme(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(stylesheet(self.dark))
        for widget in (
            getattr(self, "theme_btn", None),
            getattr(self, "unlock_btn", None),
            getattr(self, "change_btn", None),
            getattr(self, "cancel_btn", None),
            getattr(self, "save_btn", None),
        ):
            if widget is not None:
                fit_text_widget(widget)

    def toggle_theme(self) -> None:
        self.dark = not self.dark
        self.apply_theme()
        self._save_theme()

    def _build(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        top = QHBoxLayout()
        title = QLabel(COLLECTOR_TITLE)
        title.setFont(QFont(title.font().family(), 20, QFont.Weight.Bold))
        title.setWordWrap(True)
        top.addWidget(title, 1)
        self.theme_btn = QPushButton("Light/Dark")
        self.theme_btn.clicked.connect(self.toggle_theme)
        fit_text_widget(self.theme_btn)
        top.addWidget(self.theme_btn)
        layout.addLayout(top)

        version = QLabel(f"Version {__version__} · Linux collector")
        version.setObjectName("muted")
        layout.addWidget(version)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_collecting_page())
        self.stack.addWidget(self._build_review_page())
        layout.addWidget(self.stack, 1)

    def _build_collecting_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(16)
        self.collecting_label = QLabel(f"Collecting details for {self.hostname}…")
        self.collecting_label.setWordWrap(True)
        self.collecting_label.setFont(QFont(self.collecting_label.font().family(), 18, QFont.Weight.Bold))
        layout.addWidget(self.collecting_label)
        hint = QLabel("This only reads hardware details on this computer. Nothing is sent over the network.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        layout.addWidget(hint)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setMinimumHeight(28)
        layout.addWidget(self.progress)
        layout.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.close)
        fit_text_widget(cancel)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(cancel)
        layout.addLayout(row)
        return page

    def _build_review_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        self.found_label = QLabel(f"Here is what was found on {self.hostname}.")
        self.found_label.setWordWrap(True)
        self.found_label.setFont(QFont(self.found_label.font().family(), 18, QFont.Weight.Bold))
        layout.addWidget(self.found_label)

        self.serial_hint = QLabel()
        self.serial_hint.setWordWrap(True)
        self.serial_hint.setObjectName("muted")
        self.serial_hint.setVisible(False)
        layout.addWidget(self.serial_hint)
        self.unlock_btn = QPushButton("Read && Add Serial Number")
        self.unlock_btn.setObjectName("accent")
        self.unlock_btn.setToolTip("Needs your password to read serial numbers")
        self.unlock_btn.clicked.connect(self.unlock_serials)
        self.unlock_btn.setVisible(False)
        fit_text_widget(self.unlock_btn)
        layout.addWidget(self.unlock_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self.results = QTreeWidget()
        self.results.setColumnCount(5)
        self.results.setHeaderLabels(["Item", "Make", "Model", "Serial", "Details"])
        self.results.setRootIsDecorated(True)
        self.results.setAlternatingRowColors(True)
        self.results.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.results.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.results.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for index, width in enumerate((160, 140, 200, 180, 220)):
            self.results.setColumnWidth(index, width)
        layout.addWidget(self.results, 1)

        self.save_path_label = QLabel()
        self.save_path_label.setWordWrap(True)
        layout.addWidget(self.save_path_label)
        path_row = QHBoxLayout()
        self.change_btn = QPushButton("Change…")
        self.change_btn.clicked.connect(self.change_folder)
        fit_text_widget(self.change_btn)
        path_row.addWidget(self.change_btn)
        path_row.addStretch(1)
        layout.addLayout(path_row)

        buttons = QHBoxLayout()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.close)
        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("accent")
        self.save_btn.clicked.connect(self.save_file)
        fit_text_widget(self.cancel_btn)
        fit_text_widget(self.save_btn)
        buttons.addWidget(self.cancel_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.save_btn)
        layout.addLayout(buttons)
        self._refresh_save_path()
        return page

    def start_collection(self, ask_admin: bool = False) -> None:
        self.stack.setCurrentIndex(0)
        self.collecting_label.setText(f"Collecting details for {self.hostname}…")
        self._pending_items = None
        self._pending_error = ""
        self._last_ask_admin = ask_admin
        self._collect_started_ms = self._now_ms()
        worker = CollectWorker(self.scan_fn, ask_admin)
        self._worker = worker
        worker.finished_ok.connect(self._scan_ok)
        worker.finished_err.connect(self._scan_failed)
        worker.finished.connect(self._clear_worker)
        worker.start()

    def _now_ms(self) -> int:
        from time import monotonic

        return int(monotonic() * 1000)

    def _clear_worker(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()

    def _scan_ok(self, items: list) -> None:
        self._pending_items = list(items)
        self._finish_when_ready()

    def _scan_failed(self, message: str) -> None:
        self._pending_error = message
        self._finish_when_ready()

    def _finish_when_ready(self) -> None:
        elapsed = self._now_ms() - self._collect_started_ms
        remaining = self.min_collect_ms - elapsed
        if remaining > 0:
            QTimer.singleShot(remaining, self._show_collection_result)
            return
        self._show_collection_result()

    def _show_collection_result(self) -> None:
        if self._pending_error:
            QMessageBox.warning(self, COLLECTOR_TITLE, self._pending_error)
            self.close()
            return
        items = self._pending_items or []
        if not items:
            QMessageBox.warning(
                self,
                COLLECTOR_TITLE,
                "No hardware details were found on this computer.",
            )
            self.close()
            return
        self.items = items
        self._fill_results()
        self._refresh_serial_offer()
        self._refresh_save_path()
        self.stack.setCurrentIndex(1)
        self.save_btn.setEnabled(True)
        if self._last_ask_admin and self._needs_serial_unlock():
            from gstone_hardware_audit.scanner import last_admin_serial_error

            reason = last_admin_serial_error() or (
                "The PC serial was not read. Everything else from this scan was saved."
            )
            QMessageBox.warning(self, COLLECTOR_TITLE, reason)

    def _fill_results(self) -> None:
        self.results.clear()
        for parent, kids in tree_groups(self.items):
            parent_row = QTreeWidgetItem(
                [
                    parent.get("category") or "",
                    parent.get("make") or "",
                    parent.get("model") or "",
                    parent.get("serial")
                    or (SERIAL_HINT if parent.get("category") == "PC / Laptop" else ""),
                    parent.get("details") or "",
                ]
            )
            font = QFont()
            font.setBold(True)
            font.setPointSize(14)
            for column in range(5):
                parent_row.setFont(column, font)
            self.results.addTopLevelItem(parent_row)
            for child in kids:
                child_row = QTreeWidgetItem(
                    [
                        child.get("category") or "",
                        child.get("make") or "",
                        child.get("model") or "",
                        child.get("serial") or "",
                        child.get("details") or "",
                    ]
                )
                parent_row.addChild(child_row)
            parent_row.setExpanded(True)
        for column in range(self.results.columnCount()):
            self.results.resizeColumnToContents(column)

    def _needs_serial_unlock(self) -> bool:
        return any(
            item.get("category") == "PC / Laptop" and not (item.get("serial") or "").strip()
            for item in self.items
        )

    def _refresh_serial_offer(self) -> None:
        needed = self._needs_serial_unlock()
        self.unlock_btn.setVisible(needed)
        self.serial_hint.setVisible(needed)
        if needed:
            self.serial_hint.setText(
                "The system serial number needs an admin password. "
                "You can unlock it now, or carry on without it."
            )

    def unlock_serials(self) -> None:
        from gstone_hardware_audit.scanner import PASSWORD_PROMPT_MESSAGE

        QMessageBox.information(self, COLLECTOR_TITLE, PASSWORD_PROMPT_MESSAGE)
        self.start_collection(ask_admin=True)

    def _refresh_save_path(self) -> None:
        path = collector_save_path(self.scans_dir, self.hostname)
        self.save_path_label.setText(f"Save to: {path}")

    def change_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Choose a folder for the collector file",
            str(self.scans_dir),
        )
        if not chosen:
            return
        self.scans_dir = Path(chosen)
        self._refresh_save_path()

    def save_file(self) -> None:
        if not self.save_btn.isEnabled():
            return
        path = collector_save_path(self.scans_dir, self.hostname)
        if path.exists():
            box = QMessageBox(self)
            box.setWindowTitle(COLLECTOR_TITLE)
            box.setText(f"{path.name} already exists.")
            box.setInformativeText("Replace the existing file, or keep both files?")
            replace_btn = box.addButton("Replace", QMessageBox.ButtonRole.AcceptRole)
            keep_btn = box.addButton("Keep both", QMessageBox.ButtonRole.ActionRole)
            box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is keep_btn:
                path = next_available_path(path)
            elif clicked is not replace_btn:
                return
        document = build_collector_document(self.items, self.hostname)
        try:
            save_collector_document(path, document)
        except CollectorFormatError as exc:
            QMessageBox.warning(self, COLLECTOR_TITLE, str(exc))
            return
        except OSError:
            QMessageBox.warning(
                self,
                COLLECTOR_TITLE,
                f"The file could not be saved in {self.scans_dir}. Choose another folder and try again.",
            )
            return
        self.saved_path = path
        flush_saved_path(path)
        if path_is_on_removable_drive(path) or path_is_on_removable_drive(self.scans_dir):
            show_collector_close_eject_dialog(self, COLLECTOR_TITLE, path)
        else:
            QMessageBox.information(
                self,
                COLLECTOR_TITLE,
                "File has been saved — when ready, open the main program and import files.",
            )
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.requestInterruption()
        super().closeEvent(event)


def run_collector(argv: list[str] | None = None) -> int:
    try:
        from PySide6.QtWidgets import QApplication as QtApp
    except ImportError:
        print("This collector could not open its window.")
        return 1
    app = QtApp.instance() or QtApp(argv or [])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(COLLECTOR_TITLE)
    app.setApplicationVersion(__version__)
    apply_app_icon(app)
    install_dialog_polish(app)
    from gstone_hardware_audit.demo import (
        DEMO_COLLECTOR_HOST,
        DEMO_COLLECTOR_SCANS,
        demo_collector_items,
        demo_mode,
    )

    if demo_mode():
        DEMO_COLLECTOR_SCANS.mkdir(parents=True, exist_ok=True)
        window = CollectorWindow(
            scans_dir=DEMO_COLLECTOR_SCANS,
            scan_fn=lambda ask_admin=False: demo_collector_items(),
            hostname=DEMO_COLLECTOR_HOST,
        )
    else:
        window = CollectorWindow()
    window.show()
    return app.exec()
