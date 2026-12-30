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

"""Shared collector JSON format, import helpers, and folder packing."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from gstone_hardware_audit import __version__
from gstone_hardware_audit.inventory import (
    blank_item,
    clean_text,
    format_uk_date,
    relink_parents,
    utc_now,
)
from gstone_hardware_audit.launch import our_appimage_path
from gstone_hardware_audit.storage import atomic_write_json, load_json, read_limited_bytes

COLLECTOR_FORMAT = "gstone-hardware-audit-collector"
LEGACY_COLLECTOR_FORMAT = "gstone-insurance-audit-collector"
ACCEPTED_COLLECTOR_FORMATS = frozenset({COLLECTOR_FORMAT, LEGACY_COLLECTOR_FORMAT})
COLLECTOR_FORMAT_VERSION = 1
COLLECTOR_PLATFORM_LINUX = "linux"
COLLECTOR_SOURCE = "Collector"
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
PACKAGE_DIR_NAME = "gstone_hardware_audit"
COLLECTOR_APPIMAGE_NAME = "gStone-Collector.AppImage"
COLLECTOR_MARKER_NAME = "gstone-collector.json"
COLLECTOR_README_NAME = "READ ME FIRST.txt"
MAIN_APPIMAGE_GLOB = "gStone-Hardware-Audit-*-x86_64.AppImage"
USB_EXECUTE_HINT = (
    "This stick may need one extra click on the other computer — see READ ME FIRST."
)
FAT_FILESYSTEMS = frozenset({"vfat", "fat", "fat32", "fat16", "msdos"})
FAT32_FILESYSTEMS = frozenset({"vfat", "fat", "fat32", "msdos"})
EXFAT_FILESYSTEMS = frozenset({"exfat"})
OLD_COLLECTOR_NAMES = (
    "collect-linux.sh",
    "README.txt",
    "gstone-read-serials",
    PACKAGE_DIR_NAME,
)
PREPARE_README = """gStone Hardware Audit Collector

Double-click gStone-Collector. If nothing happens, right-click it → Properties → tick 'Allow executing file as program', then double-click again.

Wait while this computer is read, check the list, then click Save. If this collector is on a USB stick, click Close & Eject and wait until it says it is safe to unplug.

On the computer that keeps your gStone Hardware Audit list, open gStone Hardware Audit and click Import from Folder.

This collector only reads hardware details. It does not send anything over the network.
"""


class CollectorFormatError(Exception):
    """Plain-English collector file problem."""


def collector_root() -> Path:
    env = os.environ.get("GSTONE_COLLECTOR_ROOT", "").strip()
    if env:
        return Path(env)
    appimage = our_appimage_path()
    if appimage is not None:
        try:
            return appimage.resolve().parent
        except OSError:
            return appimage.parent
    return Path(__file__).resolve().parents[1]


def default_scans_dir(root: Path | None = None) -> Path:
    return (root or collector_root()) / "scans"


def real_scans_dir(root: Path) -> Path | None:
    """Return scans/ only when it is a real folder, not a symlink."""
    scans = Path(root) / "scans"
    try:
        if scans.is_symlink():
            return None
        if scans.is_dir():
            return scans
    except OSError:
        return None
    return None


def collector_import_folder(folder: Path) -> Path:
    """Use the scans folder when it exists, otherwise the chosen folder."""
    root = Path(folder)
    scans = real_scans_dir(root)
    if scans is not None:
        return scans
    return root


def safe_machine_filename(hostname: object) -> str:
    text = clean_text(hostname) or "machine"
    cleaned = SAFE_NAME_RE.sub("-", text).strip(".-")
    return cleaned or "machine"


def collector_save_path(folder: Path, hostname: object) -> Path:
    return Path(folder) / f"{safe_machine_filename(hostname)}.json"


def next_available_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    index = 2
    while True:
        candidate = path.with_name(f"{stem}-{index}{suffix}")
        if not candidate.exists():
            return candidate
        index += 1


def build_collector_document(
    items: list[dict[str, Any]],
    hostname: str | None = None,
    *,
    platform: str = COLLECTOR_PLATFORM_LINUX,
    collected_at: str | None = None,
) -> dict[str, Any]:
    host = clean_text(hostname) or socket.gethostname() or "this-machine"
    linked = relink_parents(items)
    return {
        "format": COLLECTOR_FORMAT,
        "format_version": COLLECTOR_FORMAT_VERSION,
        "collector_platform": clean_text(platform) or COLLECTOR_PLATFORM_LINUX,
        "collector_version": __version__,
        "collected_at": collected_at or utc_now(),
        "hostname": host,
        "items": linked,
    }


def _require_dict(payload: object) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise CollectorFormatError("This file is not a gStone collector file.")
    return payload


def validate_collector_document(payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    fmt = clean_text(data.get("format"))
    if fmt not in ACCEPTED_COLLECTOR_FORMATS:
        raise CollectorFormatError("This file is not a gStone collector file.")
    version = data.get("format_version")
    try:
        version_number = int(version)
    except (TypeError, ValueError) as exc:
        raise CollectorFormatError("This collector file is missing a usable format version.") from exc
    if version_number > COLLECTOR_FORMAT_VERSION:
        raise CollectorFormatError(
            "This collector file was made by a newer collector. Update gStone Hardware Audit and try again."
        )
    if version_number != COLLECTOR_FORMAT_VERSION:
        raise CollectorFormatError("This collector file uses a format version that this program cannot read.")
    hostname = clean_text(data.get("hostname"))
    if not hostname:
        raise CollectorFormatError("This collector file does not name the computer it came from.")
    collected_at = clean_text(data.get("collected_at"))
    if not collected_at:
        raise CollectorFormatError("This collector file is missing the collection date.")
    try:
        datetime.fromisoformat(collected_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CollectorFormatError("This collector file has a collection date that cannot be read.") from exc
    rows = data.get("items")
    if not isinstance(rows, list) or not rows:
        raise CollectorFormatError("This collector file does not contain any hardware details.")
    items: list[dict[str, Any]] = []
    for raw in rows:
        if not isinstance(raw, dict):
            raise CollectorFormatError("This collector file contains a hardware entry that cannot be read.")
        items.append(blank_item(**raw))
    if not any(item.get("category") == "PC / Laptop" for item in items):
        raise CollectorFormatError("This collector file does not include the computer itself.")
    return {
        "format": fmt,
        "format_version": COLLECTOR_FORMAT_VERSION,
        "collector_platform": clean_text(data.get("collector_platform")),
        "collector_version": clean_text(data.get("collector_version")),
        "collected_at": collected_at,
        "hostname": hostname,
        "items": relink_parents(items),
    }


def items_from_collector_document(payload: object) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    document = validate_collector_document(payload)
    scanned = format_uk_date(document["collected_at"]) or format_uk_date(utc_now())
    items: list[dict[str, Any]] = []
    for raw in document["items"]:
        item = blank_item(**raw)
        item["source"] = COLLECTOR_SOURCE
        item["last_scanned"] = scanned
        item["machine"] = item.get("machine") or document["hostname"]
        items.append(item)
    return document, relink_parents(items)


def load_collector_file(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    target = Path(path)
    if target.is_symlink():
        raise CollectorFormatError(f"Could not read {target.name}.")
    try:
        payload = json.loads(read_limited_bytes(target).decode("utf-8"))
    except OSError as exc:
        raise CollectorFormatError(f"Could not read {target.name}.") from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise CollectorFormatError(f"{target.name} is not a readable collector file.") from exc
    return items_from_collector_document(payload)


def is_collector_payload(payload: object) -> bool:
    return isinstance(payload, dict) and clean_text(payload.get("format")) in ACCEPTED_COLLECTOR_FORMATS


def collector_file_summary(path: Path) -> dict[str, Any] | None:
    payload = load_json(path, None)
    if not is_collector_payload(payload):
        return None
    try:
        document, items = items_from_collector_document(payload)
    except CollectorFormatError as exc:
        return {
            "path": path,
            "hostname": path.stem,
            "collected_at": "",
            "collected_label": "",
            "item_count": 0,
            "ok": False,
            "error": str(exc),
        }
    collected_label = format_uk_date(document["collected_at"]) or document["collected_at"]
    return {
        "path": path,
        "hostname": document["hostname"],
        "collected_at": document["collected_at"],
        "collected_label": collected_label,
        "item_count": len(items),
        "ok": True,
        "error": "",
        "document": document,
        "items": items,
    }


def find_collector_files(folder: Path) -> list[dict[str, Any]]:
    root = Path(folder)
    candidates: list[Path] = []
    seen: set[Path] = set()
    search_dirs = [root]
    scans = real_scans_dir(root)
    if scans is not None:
        search_dirs.append(scans)
    for directory in search_dirs:
        try:
            entries = sorted(directory.glob("*.json"))
        except OSError:
            continue
        for path in entries:
            if path.is_symlink():
                continue
            resolved = path.resolve()
            if resolved in seen or not path.is_file():
                continue
            seen.add(resolved)
            candidates.append(path)
    found: list[dict[str, Any]] = []
    for path in candidates:
        summary = collector_file_summary(path)
        if summary is not None:
            found.append(summary)
    found.sort(key=lambda row: (str(row.get("hostname") or "").casefold(), str(row.get("collected_at") or "")))
    return found


def friendly_save_error(exc: BaseException, folder: Path) -> str:
    err_no = getattr(exc, "errno", None)
    text = str(exc).casefold()
    if err_no == 28 or "no space" in text or "disk full" in text:
        return "There is not enough space to save the file. Free some space or choose another folder."
    if err_no in {13, 30} or "read-only" in text or "permission denied" in text:
        return (
            f"The folder {folder} cannot be written to. "
            "Choose another folder, or check that the USB stick is not locked."
        )
    return f"The file could not be saved in {folder}. Choose another folder and try again."


def save_collector_document(path: Path, document: dict[str, Any]) -> None:
    folder = path.parent
    try:
        if folder.is_symlink():
            raise CollectorFormatError(
                f"The folder {folder} is a shortcut, so the collector file was not saved there."
            )
        folder.mkdir(parents=True, exist_ok=True)
        if folder.is_symlink():
            raise CollectorFormatError(
                f"The folder {folder} is a shortcut, so the collector file was not saved there."
            )
        atomic_write_json(path, document, mode=0o600)
    except CollectorFormatError:
        raise
    except OSError as exc:
        raise CollectorFormatError(friendly_save_error(exc, folder)) from exc


def collect_linux_items(ask_admin: bool = False) -> list[dict[str, Any]]:
    from gstone_hardware_audit.scanner import scan_machine

    return scan_machine(ask_admin=ask_admin)


def _package_source_root() -> Path:
    return Path(__file__).resolve().parent


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def find_main_appimage(source_root: Path | None = None) -> Path | None:
    """Return the AppImage that Prepare Collector Folder should copy."""
    env_image = our_appimage_path()
    if env_image is not None and source_root is None and env_image.is_file():
        return env_image
    roots: list[Path] = []
    if source_root is not None:
        roots.append(Path(source_root))
    else:
        roots.append(_project_root())
    seen: set[Path] = set()
    for root in roots:
        try:
            resolved_root = root.resolve()
        except OSError:
            resolved_root = root
        if resolved_root in seen:
            continue
        seen.add(resolved_root)
        search_dirs = [resolved_root / "dist", resolved_root]
        for directory in search_dirs:
            if not directory.is_dir():
                continue
            matches = sorted(directory.glob(MAIN_APPIMAGE_GLOB), key=lambda item: item.name)
            for match in reversed(matches):
                if match.is_file():
                    return match
            named = directory / COLLECTOR_APPIMAGE_NAME
            if named.is_file() and source_root is not None:
                return named
    return None


def _decode_mount_path(value: str) -> str:
    return (
        value.replace("\\040", " ")
        .replace("\\011", "\t")
        .replace("\\012", "\n")
        .replace("\\134", "\\")
    )


def folder_is_fat32(folder: Path, *, mountinfo_text: str | None = None) -> bool:
    """True when the chosen folder sits on a FAT32 (vfat) drive."""
    fstype, _options = mount_details_for(folder, mountinfo_text=mountinfo_text)
    return fstype.casefold() in FAT32_FILESYSTEMS


def mount_record_for(
    path: Path,
    mountinfo_text: str | None = None,
) -> tuple[str, str, str, str]:
    """Return (filesystem type, mount options, mount point, source device)."""
    try:
        target = Path(path).resolve()
    except OSError:
        target = Path(path)
    text = mountinfo_text
    if text is None:
        try:
            text = Path("/proc/self/mountinfo").read_text(encoding="utf-8")
        except OSError:
            return "", "", "", ""
    best_len = -1
    best_type = ""
    best_opts = ""
    best_mount = ""
    best_source = ""
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 10 or "-" not in parts:
            continue
        try:
            separator = parts.index("-")
        except ValueError:
            continue
        if separator + 2 >= len(parts):
            continue
        mountpoint = Path(_decode_mount_path(parts[4]))
        try:
            target.relative_to(mountpoint)
        except ValueError:
            continue
        mount_len = len(str(mountpoint))
        if mount_len < best_len:
            continue
        best_len = mount_len
        best_opts = parts[5]
        best_type = parts[separator + 1]
        best_mount = str(mountpoint)
        best_source = _decode_mount_path(parts[separator + 2])
    return best_type, best_opts, best_mount, best_source


def mount_details_for(path: Path, mountinfo_text: str | None = None) -> tuple[str, str]:
    """Return (filesystem type, mount options) for the folder."""
    fstype, options, _mount, _source = mount_record_for(path, mountinfo_text=mountinfo_text)
    return fstype, options


def folder_may_need_execute_permission(
    folder: Path,
    appimage: Path | None = None,
    *,
    mountinfo_text: str | None = None,
) -> bool:
    fstype, options = mount_details_for(folder, mountinfo_text=mountinfo_text)
    kind = fstype.casefold()
    if kind in EXFAT_FILESYSTEMS:
        return False
    if kind in FAT_FILESYSTEMS:
        return True
    option_set = {part.strip() for part in options.split(",") if part.strip()}
    if "noexec" in option_set:
        return True
    target = Path(appimage) if appimage is not None else Path(folder) / COLLECTOR_APPIMAGE_NAME
    if target.is_file() and not os.access(target, os.X_OK):
        return True
    return False


def _remove_old_collector_files(dest: Path) -> None:
    for name in OLD_COLLECTOR_NAMES:
        path = dest / name
        try:
            if path.is_dir():
                shutil.rmtree(path)
            elif path.is_file() or path.is_symlink():
                path.unlink()
        except OSError:
            continue


def prepare_collector_folder(destination: Path, source_root: Path | None = None) -> Path:
    dest = Path(destination)
    appimage_src = find_main_appimage(source_root)
    if appimage_src is None:
        raise CollectorFormatError(
            "The collector program could not be found. Open gStone Hardware Audit and try Prepare Collector Folder again."
        )
    try:
        dest.mkdir(parents=True, exist_ok=True)
        _remove_old_collector_files(dest)
        collector_app = dest / COLLECTOR_APPIMAGE_NAME
        shutil.copy2(appimage_src, collector_app)
        try:
            os.chmod(collector_app, 0o755)
        except OSError:
            pass
        marker = dest / COLLECTOR_MARKER_NAME
        marker.write_text('{\n  "collector": true\n}\n', encoding="utf-8")
        (dest / COLLECTOR_README_NAME).write_text(PREPARE_README, encoding="utf-8")
        scans = dest / "scans"
        if scans.is_symlink() or (scans.exists() and not scans.is_dir()):
            scans.unlink()
        scans.mkdir(parents=True, exist_ok=True)
        if scans.is_symlink() or not scans.is_dir():
            raise OSError("The scans folder could not be created.")
    except OSError as exc:
        raise CollectorFormatError(friendly_save_error(exc, dest)) from exc
    return dest


def collected_at_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
