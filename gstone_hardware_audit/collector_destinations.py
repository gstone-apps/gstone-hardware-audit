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

"""Find USB sticks and cloud folders for the collector drive picker."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

LSBLK_COLUMNS = (
    "NAME,PATH,TYPE,LABEL,SIZE,TRAN,MOUNTPOINT,MOUNTPOINTS,RM,HOTPLUG,"
    "FSTYPE,PARTTYPE,PARTTYPENAME,PKNAME"
)
CLOUD_SERVICES = ("kDrive", "Dropbox", "OneDrive", "Nextcloud")
UUID_RE = re.compile(
    r"^(?:"
    r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}"
    r"|[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"
    r")$"
)
DEVICE_RE = re.compile(r"^/dev/[A-Za-z0-9._+-]+$")
MOUNTED_AT_RE = re.compile(r"Mounted\s+\S+\s+at\s+(.+?)\.?\s*$", re.IGNORECASE)
ALREADY_MOUNTED_RE = re.compile(r"already mounted at [`']([^'`]+)[`']", re.IGNORECASE)
EMPTY_USB_HINT = "Plug in a USB stick and click Refresh"
MOUNT_FAILED_HINT = (
    "This USB stick could not be opened. Unplug it, plug it in again, then click Refresh."
)
SKIP_TYPES = frozenset({"loop", "rom", "ram", "zram"})
SKIP_FSTYPES = frozenset({"swap", "iso9660", "udf", "squashfs", "erofs", "crypto_luks"})
SKIP_PARTTYPES = frozenset(
    {
        "c12a7328-f81f-11d2-ba4b-00a0c93ec93b",  # EFI system
        "21686148-6449-6e6f-744e-656564454649",  # BIOS boot
        "e3c9e316-0b5c-4db8-817d-f92df00215ae",  # Microsoft reserved
        "0xef",  # EFI on MBR
        "ef",
    }
)
SYSTEM_MOUNTS = frozenset(
    {"/", "/boot", "/boot/efi", "/efi", "/usr", "/var", "/opt", "/root", "/home", "[SWAP]"}
)
VOLUME_TYPES = frozenset({"disk", "part", "crypt", "lvm", "raid", "mpath", "dm"})


class UsbMountError(Exception):
    """Raised when a USB stick cannot be opened for the collector."""


@dataclass(frozen=True)
class CollectorDestination:
    kind: str
    label: str
    path: Path | None = None
    device: str | None = None


def current_user_name() -> str:
    for key in ("USER", "LOGNAME"):
        value = (os.environ.get(key) or "").strip()
        if value:
            return value
    return Path.home().name


def media_roots(user: str | None = None) -> list[Path]:
    name = user or current_user_name()
    return [Path("/run/media") / name, Path("/media") / name]


def looks_like_uuid(value: object) -> bool:
    text = str(value or "").strip()
    return bool(text) and UUID_RE.fullmatch(text) is not None


def format_usb_capacity(size_bytes: int) -> str:
    """Show stick size the way desktop file managers usually do, e.g. 7.4 GB."""
    if size_bytes <= 0:
        return ""
    units = ((1024 ** 4, "TB"), (1024 ** 3, "GB"), (1024 ** 2, "MB"), (1024, "KB"))
    for factor, name in units:
        if size_bytes >= factor:
            value = size_bytes / factor
            if abs(value - round(value)) < 0.05:
                return f"{round(value):.0f} {name}"
            return f"{value:.1f} {name}"
    return f"{size_bytes} B"


USB_DRIVE_OVER_BYTES = 128 * 1024 ** 3
GENERIC_USB_NAMES = frozenset({"usb stick", "usb drive"})


def usb_kind_name(size_bytes: int) -> str:
    """Removable drives over 128 GB are USB drives; smaller ones are USB sticks."""
    if size_bytes > USB_DRIVE_OVER_BYTES:
        return "USB drive"
    return "USB stick"


def usb_destination_label(name: str, size_bytes: int) -> str:
    size = format_usb_capacity(size_bytes)
    kind = usb_kind_name(size_bytes)
    clean_name = (name or "").strip()
    if (
        not clean_name
        or looks_like_uuid(clean_name)
        or clean_name.casefold() in GENERIC_USB_NAMES
    ):
        clean_name = kind
    if clean_name.casefold() == kind.casefold():
        return f"{size} {kind}" if size else kind
    if size:
        return f"{clean_name}, {size} {kind}"
    return f"{clean_name} {kind}"


def _mount_paths(device: dict[str, Any]) -> list[str]:
    found: list[str] = []
    raw_many = device.get("mountpoints")
    if isinstance(raw_many, list):
        found.extend(str(item) for item in raw_many if item)
    single = device.get("mountpoint")
    if single:
        found.append(str(single))
    unique: list[str] = []
    seen: set[str] = set()
    for item in found:
        text = item.strip()
        if not text or text in seen or text.startswith("["):
            continue
        seen.add(text)
        unique.append(text)
    return unique


def _truthy_flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().casefold()
    return text in {"1", "true", "yes"}


def _device_size(device: dict[str, Any]) -> int:
    try:
        return int(device.get("size") or 0)
    except (TypeError, ValueError):
        return 0


def _device_path(device: dict[str, Any]) -> str:
    path = str(device.get("path") or "").strip()
    if path:
        return path
    name = str(device.get("name") or "").strip()
    if not name:
        return ""
    if name.startswith("/dev/"):
        return name
    return f"/dev/{name}"


def _friendly_usb_name(label: object, mount: str | None = None) -> str:
    text = str(label or "").strip()
    if text and not looks_like_uuid(text):
        return text
    folder = Path(mount).name.strip() if mount else ""
    if folder and not looks_like_uuid(folder):
        return folder
    return "USB stick"


def _is_usb_or_hotplug(device: dict[str, Any], parent_usb: bool) -> bool:
    tran = str(device.get("tran") or "").strip().casefold()
    return parent_usb or tran == "usb" or _truthy_flag(device.get("hotplug"))


def _is_system_or_home_mount(mount: str) -> bool:
    text = (mount or "").strip()
    if not text:
        return False
    if text in SYSTEM_MOUNTS:
        return True
    return text == "/home" or text.startswith("/home/")


def _walk_devices(device: object) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if not isinstance(device, dict):
        return found
    found.append(device)
    for child in device.get("children") or []:
        found.extend(_walk_devices(child))
    return found


def disk_holds_system_or_home(device: dict[str, Any]) -> bool:
    """True when this disk is the running system disk or holds the home folder."""
    for node in _walk_devices(device):
        raw_many = node.get("mountpoints")
        mounts = [str(item) for item in raw_many] if isinstance(raw_many, list) else []
        single = node.get("mountpoint")
        if single:
            mounts.append(str(single))
        if any(_is_system_or_home_mount(item) for item in mounts):
            return True
        if any(str(item).strip() == "[SWAP]" for item in mounts):
            return True
    return False


def _usable_mount(device: dict[str, Any]) -> str | None:
    mounts = [item for item in _mount_paths(device) if not _is_system_or_home_mount(item)]
    if not mounts:
        return None
    mounts.sort(key=lambda item: (item.count("/"), len(item), item))
    return mounts[0]


def _fstype(device: dict[str, Any]) -> str:
    return str(device.get("fstype") or "").strip().casefold()


def _parttype(device: dict[str, Any]) -> str:
    return str(device.get("parttype") or "").strip().casefold()


def _parttypename(device: dict[str, Any]) -> str:
    return str(device.get("parttypename") or "").strip().casefold()


def _is_listable_volume(device: dict[str, Any]) -> bool:
    kind = str(device.get("type") or "").strip().casefold()
    if kind in SKIP_TYPES or kind not in VOLUME_TYPES:
        return False
    if _device_size(device) <= 0:
        return False
    if _fstype(device) in SKIP_FSTYPES:
        return False
    if _parttype(device) in SKIP_PARTTYPES:
        return False
    if "efi" in _parttypename(device) or "bios boot" in _parttypename(device):
        return False
    if any(_is_system_or_home_mount(item) for item in _mount_paths(device)):
        return False
    return True


def _collect_volumes(device: dict[str, Any]) -> list[dict[str, Any]]:
    children = [child for child in (device.get("children") or []) if isinstance(child, dict)]
    if children:
        found: list[dict[str, Any]] = []
        for child in children:
            found.extend(_collect_volumes(child))
        return found
    if _is_listable_volume(device):
        return [device]
    return []


def parse_usb_destinations(
    payload: str | dict[str, Any],
    *,
    user: str | None = None,
    roots: list[Path] | None = None,
) -> list[CollectorDestination]:
    del user, roots  # Listing comes from lsblk, not /run/media or /media folders.
    if isinstance(payload, str):
        data = json.loads(payload) if payload.strip() else {}
    else:
        data = payload
    devices = data.get("blockdevices", []) if isinstance(data, dict) else []
    found: list[CollectorDestination] = []
    seen: set[str] = set()

    for device in devices:
        if not isinstance(device, dict):
            continue
        kind = str(device.get("type") or "").strip().casefold()
        if kind in SKIP_TYPES:
            continue
        if not _is_usb_or_hotplug(device, False):
            continue
        if disk_holds_system_or_home(device):
            continue
        for volume in _collect_volumes(device):
            block = _device_path(volume)
            mount = _usable_mount(volume)
            key = mount or block
            if not key or key in seen:
                continue
            seen.add(key)
            name = _friendly_usb_name(volume.get("label"), mount)
            found.append(
                CollectorDestination(
                    kind="usb",
                    label=usb_destination_label(name, _device_size(volume)),
                    path=Path(mount) if mount else None,
                    device=block or None,
                )
            )
    found.sort(key=lambda item: item.label.casefold())
    return found


def _cloud_display_name(folder_name: str) -> str | None:
    lowered = folder_name.casefold()
    for service in CLOUD_SERVICES:
        key = service.casefold()
        if lowered == key:
            return service
        if lowered.startswith(key + " ") or lowered.startswith(key + "-") or lowered.startswith(key + "_"):
            return folder_name
    return None


def find_cloud_destinations(home: Path | None = None) -> list[CollectorDestination]:
    root = Path(home) if home is not None else Path.home()
    found: list[CollectorDestination] = []
    try:
        entries = list(root.iterdir())
    except OSError:
        return []
    for entry in entries:
        name = entry.name
        if name.startswith("."):
            continue
        display = _cloud_display_name(name)
        if display is None:
            continue
        try:
            if not entry.is_dir():
                continue
        except OSError:
            continue
        found.append(CollectorDestination(kind="cloud", label=display, path=entry))
    found.sort(key=lambda item: item.label.casefold())
    return found


def read_lsblk_json() -> str:
    try:
        result = subprocess.run(
            ["lsblk", "-J", "-b", "-o", LSBLK_COLUMNS],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return ""
    if result.returncode != 0:
        return ""
    return result.stdout or ""


def find_usb_destinations(
    *,
    lsblk_json: str | dict[str, Any] | None = None,
    user: str | None = None,
    roots: list[Path] | None = None,
) -> list[CollectorDestination]:
    payload = read_lsblk_json() if lsblk_json is None else lsblk_json
    if not payload:
        return []
    try:
        return parse_usb_destinations(payload, user=user, roots=roots)
    except (json.JSONDecodeError, TypeError, ValueError):
        return []


def find_collector_destinations(
    *,
    lsblk_json: str | dict[str, Any] | None = None,
    user: str | None = None,
    home: Path | None = None,
    roots: list[Path] | None = None,
) -> list[CollectorDestination]:
    usb = find_usb_destinations(lsblk_json=lsblk_json, user=user, roots=roots)
    cloud = find_cloud_destinations(home)
    return usb + cloud


def _safe_block_device(device: str) -> str:
    text = (device or "").strip()
    if not DEVICE_RE.fullmatch(text):
        raise UsbMountError(MOUNT_FAILED_HINT)
    return text


def parse_udisks_mount_point(output: str) -> Path | None:
    for line in (output or "").splitlines():
        text = line.strip()
        if not text:
            continue
        already = ALREADY_MOUNTED_RE.search(text)
        if already:
            return Path(already.group(1))
        mounted = MOUNTED_AT_RE.search(text)
        if mounted:
            return Path(mounted.group(1).rstrip("."))
    return None


def _mount_point_from_lsblk(device: str) -> Path | None:
    payload = read_lsblk_json()
    if not payload:
        return None
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return None
    devices = data.get("blockdevices", []) if isinstance(data, dict) else []
    for node in devices:
        for item in _walk_devices(node):
            if _device_path(item) != device and str(item.get("name") or "") != Path(device).name:
                continue
            mount = _usable_mount(item)
            if mount:
                return Path(mount)
    return None


def mount_usb_device(device: str) -> Path:
    """Mount a USB volume with udisksctl and return its folder. Never uses sudo."""
    block = _safe_block_device(device)
    existing = _mount_point_from_lsblk(block)
    if existing is not None and existing.is_dir():
        return existing
    try:
        result = subprocess.run(
            ["udisksctl", "mount", "-b", block],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        raise UsbMountError(MOUNT_FAILED_HINT) from exc
    output = f"{result.stdout or ''}\n{result.stderr or ''}"
    mount = parse_udisks_mount_point(output)
    if mount is None:
        mount = _mount_point_from_lsblk(block)
    if mount is None or not mount.is_dir():
        raise UsbMountError(MOUNT_FAILED_HINT)
    return mount


def resolve_destination_path(
    dest: CollectorDestination,
    *,
    mounter: Any = None,
) -> Path:
    if dest.path is not None:
        return dest.path
    if dest.kind != "usb" or not dest.device:
        raise UsbMountError(MOUNT_FAILED_HINT)
    opener = mounter or mount_usb_device
    return Path(opener(dest.device))
