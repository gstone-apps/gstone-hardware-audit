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

"""Start gStone Hardware Audit."""

from __future__ import annotations

import argparse
import json
import sys

from gstone_hardware_audit import APP_NAME, __version__
from gstone_hardware_audit.launch import wants_collector_mode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gstone-hardware-audit", description=APP_NAME)
    parser.add_argument("--scan", action="store_true", help="Scan this machine and print JSON (no window).")
    parser.add_argument(
        "--collect",
        action="store_true",
        help="Open the collector window, gather this machine's details, and save a collector file.",
    )
    parser.add_argument(
        "--admin",
        action="store_true",
        help="Allow a single admin prompt if the system serial cannot be read.",
    )
    parser.add_argument("--version", action="store_true", help="Print the version and exit.")
    parser.add_argument("--demo", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.version:
        print(f"{APP_NAME} {__version__}")
        return 0

    if args.demo:
        from gstone_hardware_audit.demo import activate_demo

        activate_demo()

    if args.scan:
        from gstone_hardware_audit.demo import demo_inventory, demo_mode
        from gstone_hardware_audit.scanner import scan_machine

        items = demo_inventory() if demo_mode() else scan_machine(ask_admin=args.admin)
        json.dump(items, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
        if args.admin:
            from gstone_hardware_audit.inventory import stored_serial
            from gstone_hardware_audit.scanner import last_admin_serial_error

            pc = next((item for item in items if item.get("category") == "PC / Laptop"), None)
            if pc is not None and not stored_serial(pc.get("serial")):
                reason = last_admin_serial_error()
                if reason:
                    print(reason, file=sys.stderr)
                    return 1
        return 0

    if args.collect or wants_collector_mode():
        try:
            from gstone_hardware_audit.collector_ui import run_collector
        except ImportError:
            print("This collector could not open its window.")
            return 1
        return run_collector(sys.argv)

    from PySide6.QtWidgets import QApplication

    from gstone_hardware_audit.icons import apply_app_icon
    from gstone_hardware_audit.layout import install_dialog_polish
    from gstone_hardware_audit.ui import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    apply_app_icon(app)
    install_dialog_polish(app)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
