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

"""Inventory items, re-scan dedupe, tree grouping, and multi-machine merge."""

from __future__ import annotations

import re
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Iterable


def _ignored_photo_names(value: object) -> list[str]:
    """Keep photo names from older lists so backups still load. Photos are unused."""
    names: list[str] = []
    seen: set[str] = set()
    if isinstance(value, str):
        rows: list[object] = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, (list, tuple)):
        rows = list(value)
    else:
        rows = []
    for raw in rows:
        name = str(raw or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names


CATEGORIES = (
    "PC / Laptop",
    "Monitor",
    "Drive",
    "Network",
    "USB Device",
    "Bluetooth Device",
    "Keyboard / Mouse",
    "Household / Other",
)

USER_FIELDS = ("room", "purchase_date", "value", "currency", "notes")
ITEM_KEYS = frozenset(
    {
        "id",
        "machine",
        "category",
        "make",
        "model",
        "serial",
        "details",
        "room",
        "purchase_date",
        "value",
        "currency",
        "notes",
        "last_seen",
        "last_scanned",
        "placement",
        "parent_id",
        "tran",
        "source",
        "photos",
    }
)
SOURCE_LOCAL = "Local scan"
SOURCE_REMOTE = "Remote scan"
SOURCE_COLLECTOR = "Collector"
SOURCE_MANUAL = "Manual"
SOURCE_NETWORK = "Network discovery"
SERIAL_HINT = "Not read — use Read & Add Serial Number"
MAC_RE = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
PLACEHOLDER_SERIALS = {
    "",
    "none",
    "n/a",
    "na",
    "0",
    "null",
    "unknown",
    "to be filled by o.e.m.",
    "to be filled by oem",
    "default string",
    "system serial number",
    "not specified",
    "not applicable",
    "needs admin prompt",
}
ALL_ZERO = set("0")
INTERNAL_PANEL_MARKERS = ("edp", "lvds", "dsi")
UK_DATE_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
WEBCAM_MARKERS = ("integrated", "user facing", "bison", "chicony")
INTERNAL_USB_MARKERS = (
    "bluetooth",
    "fingerprint",
    "finger print",
    "card reader",
    "sd/mmc",
    "sdmmc",
    "usb2.0-crw",
    "crw",
)
SERIAL_DETAIL_HINTS = (
    "serial needs passwordless sudo",
    "serial needs an admin password",
    "scan this remote pc again after sudo",
    "use read & add serial number",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def uk_today() -> str:
    return datetime.now().strftime("%d/%m/%Y")


def format_uk_date(value: object) -> str:
    text = clean_text(value)
    if not text:
        return ""
    if UK_DATE_RE.match(text):
        return text
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.strftime("%d/%m/%Y")
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:10], fmt).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return text


def new_id() -> str:
    return uuid.uuid4().hex


def clean_text(value: object) -> str:
    if value is None:
        return ""
    return str(value).replace("\x00", "").strip()


def is_placeholder_serial(serial: object) -> bool:
    text = clean_text(serial)
    if not text:
        return True
    folded = text.casefold()
    if folded in PLACEHOLDER_SERIALS:
        return True
    compact = folded.replace(":", "").replace("-", "").replace(" ", "")
    if compact and set(compact) <= ALL_ZERO:
        return True
    return False


def stored_serial(serial: object) -> str:
    text = clean_text(serial)
    if not text or is_placeholder_serial(text):
        return ""
    return text


def useful_mac(value: object) -> str:
    text = clean_text(value).upper().replace("-", ":")
    if not MAC_RE.match(text):
        return ""
    parts = [int(part, 16) for part in text.split(":")]
    if all(part == 0 for part in parts):
        return ""
    if all(part == 255 for part in parts):
        return ""
    if parts[0] & 1:
        return ""
    if parts[0] == 0 and parts[1] == 0:
        return ""
    return text


USB_ID_RE = re.compile(r"\b([0-9a-f]{4}):([0-9a-f]{4})\b", re.I)


def usb_id_from_details(value: object) -> str:
    match = USB_ID_RE.search(clean_text(value))
    if not match:
        return ""
    return f"{match.group(1).casefold()}:{match.group(2).casefold()}"


def useful_bluetooth_mac(value: object) -> str:
    """Bluetooth addresses, including random LE addresses with the multicast bit set."""
    text = clean_text(value).upper().replace("-", ":")
    match = re.search(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", text)
    if not match:
        return ""
    text = match.group(0)
    if not MAC_RE.match(text):
        return ""
    parts = [int(part, 16) for part in text.split(":")]
    if all(part == 0 for part in parts):
        return ""
    if all(part == 255 for part in parts):
        return ""
    return text


def parse_value(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = clean_text(value).replace(",", "").replace("£", "").replace("$", "").replace("€", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def is_builtin_webcam(make: object, model: object) -> bool:
    blob = f"{clean_text(make)} {clean_text(model)}".casefold()
    if any(marker in blob for marker in WEBCAM_MARKERS):
        return True
    if "realtek" in blob and ("camera" in blob or "uvc" in blob or "webcam" in blob):
        return True
    return False


def is_internal_usb_part(make: object, model: object) -> bool:
    """Built-in laptop USB bits that belong under the PC, not as separate items."""
    if is_builtin_webcam(make, model):
        return True
    blob = f"{clean_text(make)} {clean_text(model)}".casefold()
    return any(marker in blob for marker in INTERNAL_USB_MARKERS)


def clean_serial_hint_details(details: object) -> str:
    """Drop serial-password explanations so Details only keeps hardware facts."""
    text = clean_text(details)
    if not text:
        return ""
    parts = [part.strip() for part in text.split("·")]
    kept: list[str] = []
    for part in parts:
        folded = part.casefold()
        if any(hint in folded for hint in SERIAL_DETAIL_HINTS):
            continue
        if part:
            kept.append(part)
    return " · ".join(kept)


def connector_is_internal(details: object) -> bool:
    text = clean_text(details).casefold()
    return any(marker in text for marker in INTERNAL_PANEL_MARKERS)


def drive_is_external(item: dict[str, Any]) -> bool:
    details = clean_text(item.get("details")).casefold()
    tran = clean_text(item.get("tran")).casefold()
    if tran in {"nvme", "sata", "ata", "sas", "emmc", "mmc"}:
        return False
    if "emmc" in details or details.endswith("mmc"):
        return False
    if tran == "usb" or details.endswith("usb") or " · usb" in details:
        return True
    return False


def classify_placement(item: dict[str, Any]) -> str:
    category = clean_text(item.get("category"))
    machine = clean_text(item.get("machine"))
    if category == "Household / Other" or machine.casefold() == "manual":
        return "primary"
    if category == "PC / Laptop":
        return "primary"
    if category == "Monitor":
        return "internal" if connector_is_internal(item.get("details")) else "primary"
    if category == "Drive":
        return "primary" if drive_is_external(item) else "internal"
    if category == "Network":
        return "internal"
    if category == "USB Device":
        return "internal" if is_internal_usb_part(item.get("make"), item.get("model")) else "primary"
    if category == "Bluetooth Device":
        return "primary"
    if category == "Keyboard / Mouse":
        return "primary"
    return "primary"


def blank_item(**overrides: Any) -> dict[str, Any]:
    item = {
        "id": new_id(),
        "machine": "Manual",
        "category": "Household / Other",
        "make": "",
        "model": "",
        "serial": "",
        "details": "",
        "room": "",
        "purchase_date": "",
        "value": None,
        "currency": "£",
        "notes": "",
        "last_seen": utc_now(),
        "last_scanned": "",
        "placement": "",
        "parent_id": "",
        "tran": "",
        "source": "",
        "photos": [],
    }
    item.update({key: value for key, value in overrides.items() if key in ITEM_KEYS})
    item["make"] = clean_text(item.get("make"))
    item["model"] = clean_text(item.get("model"))
    item["serial"] = stored_serial(item.get("serial"))
    if item.get("category") == "Network":
        item["serial"] = useful_mac(item.get("serial"))
    item["details"] = clean_serial_hint_details(item.get("details"))
    item["room"] = clean_text(item.get("room"))
    item["purchase_date"] = clean_text(item.get("purchase_date"))
    item["notes"] = clean_text(item.get("notes"))
    item["machine"] = clean_text(item.get("machine")) or "Manual"
    item["category"] = clean_text(item.get("category")) or "Household / Other"
    item["currency"] = clean_text(item.get("currency")) or "£"
    item["value"] = parse_value(item.get("value"))
    item["tran"] = clean_text(item.get("tran"))
    item["parent_id"] = clean_text(item.get("parent_id"))
    item["source"] = clean_text(item.get("source"))
    item["photos"] = _ignored_photo_names(item.get("photos"))
    if not item["source"] and clean_text(overrides.get("source")):
        item["source"] = clean_text(overrides.get("source"))
    if not item.get("id"):
        item["id"] = new_id()
    if not item.get("last_seen"):
        item["last_seen"] = utc_now()
    provided_scanned = clean_text(overrides.get("last_scanned")) if "last_scanned" in overrides else ""
    if provided_scanned:
        scanned = format_uk_date(provided_scanned) or uk_today()
    else:
        scanned = format_uk_date(item.get("last_seen")) or uk_today()
    item["last_scanned"] = scanned
    placement = clean_text(item.get("placement")).casefold()
    item["placement"] = placement if placement in {"primary", "internal"} else classify_placement(item)
    return item


def match_keys(item: dict[str, Any]) -> list[tuple]:
    """Identity keys for re-scan, collector import, and merge."""
    category = clean_text(item.get("category"))
    serial = clean_text(item.get("serial"))
    machine = clean_text(item.get("machine"))
    make = clean_text(item.get("make")).casefold()
    model = clean_text(item.get("model")).casefold()
    details = clean_text(item.get("details")).casefold()
    keys: list[tuple] = []
    if category == "PC / Laptop":
        if machine:
            keys.append(("pc-machine", category, machine.casefold()))
        if not is_placeholder_serial(serial):
            keys.append(("pc-serial", category, serial.casefold()))
        return keys or [("pc-machine", category, "")]
    if category == "Bluetooth Device":
        mac = useful_bluetooth_mac(item.get("details"))
        if mac:
            keys.append(("bluetooth-mac", machine.casefold(), mac))
        if not is_placeholder_serial(serial):
            keys.append(("serial", category, serial.casefold()))
        if keys:
            return keys
        keys.append(("fallback", category, machine.casefold(), make, model, details))
        return keys
    if category == "Keyboard / Mouse":
        usb_id = usb_id_from_details(item.get("details"))
        if usb_id and not is_placeholder_serial(serial):
            keys.append(("keyboard-mouse", usb_id, serial.casefold()))
        elif usb_id:
            keys.append(("keyboard-mouse-id", machine.casefold(), usb_id, model))
        if not is_placeholder_serial(serial):
            keys.append(("serial", category, serial.casefold()))
        if keys:
            return keys
        keys.append(("fallback", category, machine.casefold(), make, model, details))
        return keys
    placement = clean_text(item.get("placement")).casefold() or classify_placement(item)
    internal = placement == "internal"
    if not is_placeholder_serial(serial):
        if internal:
            keys.append(("internal-serial", machine.casefold(), category, serial.casefold()))
        keys.append(("serial", category, serial.casefold()))
        return keys
    if internal:
        keys.append(("internal-fallback", machine.casefold(), category, make, model))
    keys.append(("fallback", category, machine.casefold(), make, model, details))
    return keys


def match_key(item: dict[str, Any]) -> tuple:
    """Primary identity key for re-scan and merge."""
    return match_keys(item)[0]


def _keep_user_fields(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(existing)
    merged["machine"] = incoming.get("machine") or existing.get("machine")
    merged["category"] = incoming.get("category") or existing.get("category")
    merged["make"] = incoming.get("make") or existing.get("make")
    merged["model"] = incoming.get("model") or existing.get("model")
    incoming_serial = stored_serial(incoming.get("serial"))
    existing_serial = stored_serial(merged.get("serial"))
    if incoming_serial:
        merged["serial"] = incoming_serial
    else:
        merged["serial"] = existing_serial
    if incoming.get("details"):
        merged["details"] = incoming.get("details")
    if incoming.get("tran"):
        merged["tran"] = incoming.get("tran")
    if incoming.get("placement"):
        merged["placement"] = incoming.get("placement")
    if incoming.get("source"):
        merged["source"] = incoming.get("source")
    merged["last_seen"] = incoming.get("last_seen") or utc_now()
    merged["last_scanned"] = format_uk_date(incoming.get("last_scanned")) or uk_today()
    for field in USER_FIELDS:
        if field == "value":
            if existing.get("value") is None and incoming.get("value") is not None:
                merged["value"] = incoming.get("value")
            else:
                merged["value"] = existing.get("value")
        else:
            existing_text = clean_text(existing.get(field))
            if existing_text:
                merged[field] = existing.get(field)
            elif incoming.get(field) not in (None, ""):
                merged[field] = incoming.get(field)
    existing_photos = list(existing.get("photos") or [])
    incoming_photos = list(incoming.get("photos") or [])
    merged["photos"] = existing_photos or incoming_photos
    return merged


def relink_parents(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach internal parts to the PC / Laptop row for the same machine."""
    normalised = [blank_item(**item) for item in items]
    pc_by_machine: dict[str, str] = {}
    for item in normalised:
        item["placement"] = classify_placement(item)
        if item["category"] == "PC / Laptop":
            pc_by_machine[item["machine"].casefold()] = item["id"]
            item["parent_id"] = ""
            item["placement"] = "primary"
    for item in normalised:
        if item["placement"] != "internal":
            item["parent_id"] = ""
            continue
        parent_id = pc_by_machine.get(item["machine"].casefold(), "")
        item["parent_id"] = parent_id
        if not parent_id:
            # No parent PC in the list: keep the part visible as its own row.
            item["placement"] = "primary"
    return normalised


def _index_match_keys(items: list[dict[str, Any]]) -> dict[tuple, int]:
    index: dict[tuple, int] = {}
    for pos, item in enumerate(items):
        for key in match_keys(item):
            index[key] = pos
    return index


def _find_match(index: dict[tuple, int], item: dict[str, Any]) -> int | None:
    for key in match_keys(item):
        if key in index:
            return index[key]
    return None


def merge_items(existing: Iterable[dict[str, Any]], incoming: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge scanned or imported rows into a master list without duplicates."""
    result: list[dict[str, Any]] = [blank_item(**item) if isinstance(item, dict) else item for item in existing]
    index = _index_match_keys(result)
    for raw in incoming:
        item = blank_item(**raw) if isinstance(raw, dict) else None
        if item is None:
            continue
        pos = _find_match(index, item)
        if pos is not None:
            kept_id = result[pos]["id"]
            result[pos] = blank_item(**_keep_user_fields(result[pos], item))
            result[pos]["id"] = kept_id
        else:
            result.append(item)
        index = _index_match_keys(result)
    return relink_parents(result)


def dedupe_items(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse duplicate rows, keeping the first id and any user-entered notes."""
    return merge_items([], items)


def inventory_document(items: list[dict[str, Any]]) -> dict[str, Any]:
    from gstone_hardware_audit import __version__

    return {
        "app": "gStone Hardware Audit",
        "version": __version__,
        "saved_at": utc_now(),
        "items": items,
    }


def infer_source(item: dict[str, Any], local_hostname: str = "") -> str:
    source = clean_text(item.get("source"))
    if source:
        return source
    machine = clean_text(item.get("machine"))
    category = clean_text(item.get("category"))
    if machine.casefold() == "manual" or category == "Household / Other":
        return SOURCE_MANUAL
    if local_hostname and machine.casefold() == local_hostname.casefold():
        return SOURCE_LOCAL
    if machine:
        return SOURCE_REMOTE
    return SOURCE_MANUAL


def migrate_loaded_items(items: Iterable[dict[str, Any]], local_hostname: str = "") -> list[dict[str, Any]]:
    """Clear placeholder serials and junk MACs, and fill missing source labels."""
    migrated: list[dict[str, Any]] = []
    for raw in items:
        item = blank_item(**raw) if isinstance(raw, dict) else None
        if item is None:
            continue
        item["serial"] = stored_serial(item.get("serial"))
        if item.get("category") == "Network":
            item["serial"] = useful_mac(item.get("serial"))
        item["source"] = infer_source(item, local_hostname=local_hostname)
        item["details"] = clean_serial_hint_details(item.get("details"))
        if item.get("category") == "Drive":
            from gstone_hardware_audit.scanner import infer_drive_make, tidy_drive_identity

            make, model, details = tidy_drive_identity(
                item.get("make"),
                item.get("model"),
                item.get("details"),
                item.get("tran"),
            )
            item["make"] = make if make == "Card reader" else (infer_drive_make(make, model) or make)
            item["model"] = model
            item["details"] = details
        if item.get("category") == "USB Device":
            make = clean_text(item.get("make")).rstrip("-").strip()
            if make.casefold() in {"generic", "generic-"}:
                make = ""
            item["make"] = make
        migrated.append(item)
    return relink_parents(migrated)


def items_from_document(payload: object) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = payload.get("items", [])
    else:
        rows = []
    items: list[dict[str, Any]] = []
    if not isinstance(rows, list):
        return items
    for raw in rows:
        if isinstance(raw, dict):
            items.append(blank_item(**raw))
    return relink_parents(items)


def _machine_sort_key(name: object) -> str:
    return clean_text(name).casefold()


def tree_groups(items: Iterable[dict[str, Any]]) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """Return primary rows with internals, machines kept together and sorted by name."""
    linked = relink_parents(list(items))
    children: dict[str, list[dict[str, Any]]] = {}
    pcs: dict[str, dict[str, Any]] = {}
    externals: dict[str, list[dict[str, Any]]] = {}
    manuals: list[dict[str, Any]] = []
    orphans: list[dict[str, Any]] = []
    for item in linked:
        if item.get("placement") == "internal" and item.get("parent_id"):
            children.setdefault(item["parent_id"], []).append(item)
            continue
        machine = clean_text(item.get("machine"))
        if item.get("category") == "PC / Laptop":
            pcs[machine.casefold()] = item
            continue
        if machine.casefold() == "manual" or item.get("category") == "Household / Other":
            manuals.append(item)
            continue
        if machine:
            externals.setdefault(machine.casefold(), []).append(item)
        else:
            orphans.append(item)
    groups: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []

    def add_parent(parent: dict[str, Any]) -> None:
        kids = children.get(parent["id"], [])
        kids.sort(key=lambda row: (clean_text(row.get("category")), clean_text(row.get("model"))))
        groups.append((parent, kids))

    machine_names = sorted(set(pcs) | set(externals), key=_machine_sort_key)
    for machine in machine_names:
        pc = pcs.get(machine)
        if pc is not None:
            add_parent(pc)
        extras = externals.get(machine, [])
        extras.sort(
            key=lambda row: (
                clean_text(row.get("category")),
                clean_text(row.get("make")),
                clean_text(row.get("model")),
            )
        )
        for extra in extras:
            add_parent(extra)
    manuals.sort(key=lambda row: (clean_text(row.get("category")), clean_text(row.get("model"))))
    for item in manuals:
        add_parent(item)
    for item in orphans:
        add_parent(item)
    return groups


def flatten_tree(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for parent, kids in tree_groups(items):
        rows.append(parent)
        rows.extend(kids)
    return rows


def summary_counts(items: Iterable[dict[str, Any]]) -> tuple[int, int]:
    linked = relink_parents(list(items))
    primary = sum(1 for item in linked if item.get("placement") != "internal")
    internal = sum(1 for item in linked if item.get("placement") == "internal")
    return primary, internal


def child_items(items: Iterable[dict[str, Any]], parent_id: str) -> list[dict[str, Any]]:
    return [item for item in items if item.get("parent_id") == parent_id]


def attached_devices(items: Iterable[dict[str, Any]], machine_item: dict[str, Any]) -> list[dict[str, Any]]:
    """Internal parts and external devices that belong to this PC / Laptop."""
    machine = clean_text(machine_item.get("machine")).casefold()
    parent_id = clean_text(machine_item.get("id"))
    attached: list[dict[str, Any]] = []
    for item in items:
        if item.get("id") == parent_id:
            continue
        if item.get("parent_id") == parent_id:
            attached.append(item)
            continue
        if machine and clean_text(item.get("machine")).casefold() == machine:
            attached.append(item)
    return attached


def is_named_machine(name: object) -> bool:
    machine = clean_text(name)
    return bool(machine) and machine.casefold() != "manual"


def machine_name_for_item(item: dict[str, Any] | None) -> str:
    """Return the machine a list row belongs to, or empty for household items."""
    if not item:
        return ""
    machine = clean_text(item.get("machine"))
    category = clean_text(item.get("category"))
    if not is_named_machine(machine) or category == "Household / Other":
        return ""
    return machine


def inventory_machine_names(items: Iterable[dict[str, Any]]) -> list[str]:
    """Machine names that can be printed on their own, sorted for a dropdown."""
    names: list[str] = []
    seen: set[str] = set()
    for item in items:
        machine = machine_name_for_item(item)
        if not machine:
            continue
        key = machine.casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(machine)
    names.sort(key=_machine_sort_key)
    return names


def items_for_machine(items: Iterable[dict[str, Any]], machine: object) -> list[dict[str, Any]]:
    """The PC, its internal parts, and its external, Bluetooth, and keyboard/mouse items."""
    wanted = clean_text(machine).casefold()
    if not is_named_machine(wanted):
        return []
    return [
        item
        for item in items
        if machine_name_for_item(item).casefold() == wanted
    ]


def total_value(items: Iterable[dict[str, Any]]) -> tuple[float, str]:
    total = 0.0
    currency = "£"
    seen_currency = False
    for item in items:
        amount = parse_value(item.get("value"))
        if amount is None:
            continue
        total += amount
        if not seen_currency and clean_text(item.get("currency")):
            currency = clean_text(item.get("currency"))
            seen_currency = True
    return total, currency


def format_money(amount: float, currency: str = "£") -> str:
    symbol = currency or "£"
    if abs(amount - round(amount)) < 0.001:
        return f"{symbol}{amount:,.0f}"
    return f"{symbol}{amount:,.2f}"
