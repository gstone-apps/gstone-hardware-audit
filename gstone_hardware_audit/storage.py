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

"""Atomic private writes for inventory and UI settings."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

APP_DIR_NAME = "gstone-hardware-audit"
DEMO_APP_DIR_NAME = "gstone-hardware-audit-demo"
LEGACY_APP_DIR_NAME = "gstone-insurance-audit"
MIGRATION_MARKER_NAME = ".migrated-from-gstone-insurance-audit"
FILE_MODE = 0o600
DIR_MODE = 0o700
MAX_UNTRUSTED_BYTES = 20 * 1024 * 1024
MAX_OWN_INVENTORY_BYTES = 256 * 1024 * 1024
INVENTORY_UNREADABLE_MESSAGE = (
    "Your saved list could not be read. The file was left unchanged. "
    "Restore from a backup instead of saving over it."
)


class InventoryReadError(Exception):
    """The saved list could not be read and must not be overwritten."""


def share_dir() -> Path:
    return Path.home() / ".local" / "share"


def user_data_dir() -> Path:
    from gstone_hardware_audit.demo import demo_mode

    if demo_mode():
        return share_dir() / DEMO_APP_DIR_NAME
    migrate_legacy_user_data()
    return share_dir() / APP_DIR_NAME


def legacy_data_dir() -> Path:
    return share_dir() / LEGACY_APP_DIR_NAME


def inventory_path() -> Path:
    return user_data_dir() / "inventory.json"


def ui_settings_path() -> Path:
    return user_data_dir() / "ui.json"


def ignored_devices_path() -> Path:
    return user_data_dir() / "ignored-devices.json"


def last_discovery_path() -> Path:
    return user_data_dir() / "last-discovery.json"


def ensure_data_dir(path: Path | None = None) -> Path:
    folder = path or user_data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, DIR_MODE)
    except OSError:
        pass
    return folder


def _copy_missing(src: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        target = dest / item.name
        if item.is_dir():
            _copy_missing(item, target)
        elif item.is_file() and not target.exists():
            shutil.copy2(item, target)


def _files_match(src: Path, dest: Path) -> bool:
    for item in src.rglob("*"):
        if not item.is_file():
            continue
        copied = dest / item.relative_to(src)
        if not copied.is_file():
            return False
        try:
            if item.read_bytes() != copied.read_bytes():
                return False
        except OSError:
            return False
    return True


def migrate_legacy_user_data() -> None:
    """Move saved data from the previous folder name, once, without dropping files."""
    old_dir = legacy_data_dir()
    new_dir = share_dir() / APP_DIR_NAME
    if not old_dir.is_dir():
        return
    marker = new_dir / MIGRATION_MARKER_NAME
    if marker.is_file():
        return
    try:
        if not new_dir.exists():
            shutil.copytree(old_dir, new_dir)
        else:
            _copy_missing(old_dir, new_dir)
        if not new_dir.is_dir():
            return
        try:
            os.chmod(new_dir, DIR_MODE)
        except OSError:
            pass
        marker.write_text("Migrated from gstone-insurance-audit.\n", encoding="utf-8")
        try:
            os.chmod(marker, FILE_MODE)
        except OSError:
            pass
        if _files_match(old_dir, new_dir):
            shutil.rmtree(old_dir)
    except OSError:
        return


def atomic_write_bytes(path: Path, data: bytes, mode: int = FILE_MODE) -> None:
    """Write bytes via mkstemp in the target directory, then os.replace."""
    ensure_data_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        try:
            os.chmod(path, mode)
        except OSError:
            pass
    except Exception:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, payload: Any, mode: int = FILE_MODE) -> None:
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    atomic_write_bytes(path, text.encode("utf-8"), mode=mode)


def read_limited_bytes(path: Path, limit: int | None = None) -> bytes:
    """Read a file only when it is within the untrusted-input size limit."""
    target = Path(path)
    max_bytes = MAX_UNTRUSTED_BYTES if limit is None else limit
    size = target.stat().st_size
    if size > max_bytes:
        raise OSError(f"{target.name} is larger than the {max_bytes} byte limit.")
    with target.open("rb") as handle:
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise OSError(f"{target.name} is larger than the {max_bytes} byte limit.")
    return data


def load_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(read_limited_bytes(path).decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return default


def load_own_inventory(path: Path | None = None) -> Any:
    """Load the app's own inventory.json without the untrusted-input size cap."""
    target = Path(path) if path is not None else inventory_path()
    try:
        present = target.exists() or target.is_symlink()
    except OSError as exc:
        raise InventoryReadError(INVENTORY_UNREADABLE_MESSAGE) from exc
    if not present:
        return {"items": []}
    try:
        if target.is_symlink() or not target.is_file():
            raise InventoryReadError(INVENTORY_UNREADABLE_MESSAGE)
        payload = json.loads(read_limited_bytes(target, limit=MAX_OWN_INVENTORY_BYTES).decode("utf-8"))
    except InventoryReadError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InventoryReadError(INVENTORY_UNREADABLE_MESSAGE) from exc
    return payload
