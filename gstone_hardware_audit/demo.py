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

"""Made-up inventory used by the hidden --demo mode."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from gstone_hardware_audit.discovery import DiscoveredDevice
from gstone_hardware_audit.inventory import (
    SOURCE_COLLECTOR,
    SOURCE_LOCAL,
    SOURCE_MANUAL,
    SOURCE_REMOTE,
    blank_item,
    inventory_document,
    relink_parents,
)
from gstone_hardware_audit.storage import atomic_write_json, inventory_path, ui_settings_path

DEMO_ENV = "GSTONE_DEMO"
DEMO_DIR_NAME = "gstone-hardware-audit-demo"
DEMO_COLLECTOR_HOST = "Kids-Laptop"
DEMO_COLLECTOR_SCANS = Path("/tmp/USB-Stick/scans")
DEMO_SCANNED = "15/12/2026"


def demo_mode() -> bool:
    return os.environ.get(DEMO_ENV, "").strip() not in {"", "0", "false", "no", "off"}


def activate_demo() -> None:
    """Turn on demo mode and load the made-up list into a separate data folder."""
    os.environ[DEMO_ENV] = "1"
    from gstone_hardware_audit.storage import ensure_data_dir, user_data_dir

    folder = ensure_data_dir(user_data_dir())
    atomic_write_json(inventory_path(), inventory_document(demo_inventory()))
    settings = {"theme": "dark", "auto_backup": False}
    existing = ui_settings_path()
    if existing.is_file():
        from gstone_hardware_audit.storage import load_json

        loaded = load_json(existing, {})
        if isinstance(loaded, dict) and loaded.get("theme") in {"dark", "light"}:
            settings["theme"] = loaded["theme"]
    atomic_write_json(ui_settings_path(), settings)
    DEMO_COLLECTOR_SCANS.mkdir(parents=True, exist_ok=True)
    _ = folder


def _item(**overrides: Any) -> dict[str, Any]:
    overrides.setdefault("last_scanned", DEMO_SCANNED)
    overrides.setdefault("currency", "£")
    return blank_item(**overrides)


def demo_inventory() -> list[dict[str, Any]]:
    living = "demo-living-room-pc"
    kids = "demo-kids-laptop"
    items = [
        _item(
            id=living,
            machine="Living-Room-PC",
            category="PC / Laptop",
            make="Dell",
            model="OptiPlex 7090",
            serial="DEMO-LRPC-1001",
            details="Intel Core i5-10500 · 16 GB RAM",
            room="Living room",
            purchase_date="12/03/2022",
            value=649,
            notes="Family desktop",
            source=SOURCE_LOCAL,
        ),
        _item(
            machine="Living-Room-PC",
            category="Drive",
            make="Samsung",
            model="870 EVO 1TB",
            serial="DEMO-SSD-LR01",
            details="SATA · 1 TB",
            room="Living room",
            parent_id=living,
            placement="internal",
            source=SOURCE_LOCAL,
        ),
        _item(
            machine="Living-Room-PC",
            category="Network",
            make="Intel",
            model="Ethernet Connection I219-LM",
            serial="02:50:10:00:01:10",
            details="enp0s31f6 · 192.168.50.10",
            room="Living room",
            parent_id=living,
            placement="internal",
            source=SOURCE_LOCAL,
        ),
        _item(
            machine="Living-Room-PC",
            category="Network",
            make="Intel",
            model="Wi-Fi 6 AX201",
            serial="02:50:10:00:01:11",
            details="wlp2s0 · 192.168.50.10",
            room="Living room",
            parent_id=living,
            placement="internal",
            source=SOURCE_LOCAL,
        ),
        _item(
            machine="Living-Room-PC",
            category="Monitor",
            make="Dell",
            model="P2419H",
            serial="DEMO-MON-LR01",
            details="HDMI · 1920x1080",
            room="Living room",
            purchase_date="12/03/2022",
            value=129,
            source=SOURCE_LOCAL,
        ),
        _item(
            machine="Living-Room-PC",
            category="USB Device",
            make="SanDisk",
            model="Ultra USB 3.0 64GB",
            serial="DEMO-USB-LR01",
            details="USB stick",
            room="Living room",
            value=12,
            source=SOURCE_LOCAL,
        ),
        _item(
            machine="Living-Room-PC",
            category="Bluetooth Device",
            make="Sony",
            model="WH-1000XM4",
            serial="DEMO-BT-SONY01",
            details="Headphones · 02:50:B7:10:00:01",
            room="Living room",
            purchase_date="04/11/2023",
            value=249,
            source=SOURCE_LOCAL,
        ),
        _item(
            machine="Living-Room-PC",
            category="Bluetooth Device",
            make="JBL",
            model="Flip 6",
            serial="",
            details="Speaker · 02:50:B7:10:00:02",
            room="Living room",
            notes="Serial on the box",
            source=SOURCE_LOCAL,
        ),
        _item(
            machine="Living-Room-PC",
            category="Keyboard / Mouse",
            make="Logitech",
            model="MK270",
            serial="DEMO-KB-LR01",
            details="Wireless keyboard and mouse · USB receiver",
            room="Living room",
            value=29,
            source=SOURCE_LOCAL,
        ),
        _item(
            id=kids,
            machine="Kids-Laptop",
            category="PC / Laptop",
            make="Lenovo",
            model="IdeaPad 3 15ALC6",
            serial="DEMO-KIDS-2002",
            details="AMD Ryzen 5 5500U · 8 GB RAM",
            room="Kids bedroom",
            purchase_date="20/08/2023",
            value=429,
            source=SOURCE_COLLECTOR,
        ),
        _item(
            machine="Kids-Laptop",
            category="Drive",
            make="SK hynix",
            model="BC711 512GB",
            serial="DEMO-SSD-KD01",
            details="NVMe · 512 GB",
            room="Kids bedroom",
            parent_id=kids,
            placement="internal",
            source=SOURCE_COLLECTOR,
        ),
        _item(
            machine="Kids-Laptop",
            category="Monitor",
            make="Lenovo",
            model="Built-in display",
            serial="",
            details="eDP · 1920x1080",
            room="Kids bedroom",
            parent_id=kids,
            placement="internal",
            source=SOURCE_COLLECTOR,
        ),
        _item(
            machine="Kids-Laptop",
            category="Network",
            make="Realtek",
            model="RTL8822CE",
            serial="02:50:10:00:02:11",
            details="wlan0 · 192.168.50.11",
            room="Kids bedroom",
            parent_id=kids,
            placement="internal",
            source=SOURCE_COLLECTOR,
        ),
        _item(
            machine="Kids-Laptop",
            category="Bluetooth Device",
            make="Anker",
            model="Soundcore Life Q30",
            serial="DEMO-BT-ANK01",
            details="Headphones · 02:50:B7:10:00:03",
            room="Kids bedroom",
            value=59,
            source=SOURCE_COLLECTOR,
        ),
        _item(
            machine="Kids-Laptop",
            category="Keyboard / Mouse",
            make="Lenovo",
            model="Wireless Mouse",
            serial="",
            details="Bluetooth mouse",
            room="Kids bedroom",
            notes="Make and serial from the label",
            source=SOURCE_COLLECTOR,
        ),
        _item(
            machine="Office-Desktop",
            category="PC / Laptop",
            make="HP",
            model="EliteDesk 800 G6",
            serial="DEMO-OFF-3003",
            details="Intel Core i7-10700 · 32 GB RAM",
            room="Office",
            purchase_date="02/01/2021",
            value=799,
            source=SOURCE_REMOTE,
        ),
        _item(
            machine="Manual",
            category="Household / Other",
            make="Samsung",
            model="UE50AU7100",
            serial="DEMO-TV-4004",
            details="50 inch TV · added by hand",
            room="Living room",
            purchase_date="18/12/2021",
            value=399,
            notes="Added by hand from the label",
            source=SOURCE_MANUAL,
        ),
        _item(
            machine="Manual",
            category="Household / Other",
            make="HP",
            model="LaserJet M209dw",
            serial="DEMO-PRN-5005",
            details="Wi-Fi printer · added by hand",
            room="Office",
            purchase_date="09/06/2024",
            value=119,
            notes="Added by hand from the label",
            source=SOURCE_MANUAL,
        ),
    ]
    return relink_parents(items)


def demo_collector_items() -> list[dict[str, Any]]:
    return [item for item in demo_inventory() if item.get("machine") == DEMO_COLLECTOR_HOST]


def demo_local_scan_items() -> list[dict[str, Any]]:
    return [item for item in demo_inventory() if item.get("machine") == "Living-Room-PC"]


def demo_discovery_devices() -> list[DiscoveredDevice]:
    rows = (
        ("Living-Room-PC", "192.168.50.10", "02:50:10:00:01:10", "Dell", "Computer", True, True),
        ("Kids-Laptop", "192.168.50.11", "02:50:10:00:02:11", "Lenovo", "Computer", True, True),
        ("Office-Desktop", "192.168.50.12", "02:50:10:00:03:10", "HP", "Computer", True, True),
        ("Lounge-TV", "192.168.50.20", "02:50:10:00:20:01", "Samsung", "TV", False, True),
        ("Hall-Printer", "192.168.50.21", "02:50:10:00:21:01", "HP", "Printer", False, True),
        ("Games-Console", "192.168.50.22", "02:50:10:00:22:01", "Sony", "Console", False, False),
        ("Guest-Phone", "192.168.50.30", "02:50:10:00:30:01", "Apple", "Phone", False, False),
        ("Study-Laptop", "192.168.50.13", "02:50:10:00:04:11", "Acer", "Computer", True, False),
    )
    devices: list[DiscoveredDevice] = []
    for name, ip, mac, maker, kind, ssh_open, already in rows:
        devices.append(
            DiscoveredDevice(
                name=name,
                ip=ip,
                mac=mac,
                maker=maker,
                type_guess=kind,
                ssh_open=ssh_open,
                already_in_inventory=already,
                online=True,
                hostname=name,
                lan_ip=ip,
                ignore_key=mac,
                inventory_machine=name if already and kind == "Computer" else "",
            )
        )
    return devices
