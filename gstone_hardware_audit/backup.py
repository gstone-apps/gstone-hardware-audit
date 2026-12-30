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

"""Zip backups of the inventory and a printable list."""

from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from gstone_hardware_audit.gstone_config import configured_backup_dir
from gstone_hardware_audit.inventory import (
    inventory_document,
    items_from_document,
    merge_items,
)
from gstone_hardware_audit.storage import (
    FILE_MODE,
    MAX_UNTRUSTED_BYTES,
    atomic_write_json,
    inventory_path,
    load_json,
    read_limited_bytes,
    ui_settings_path,
)

MANUAL_PREFIX = "gstone-hardware-audit-"
AUTO_PREFIX = "gstone-hardware-audit-auto-"
AUTO_KEEP = 10
STAMP_RE = re.compile(r"^(\d{8}-\d{6})(?:-\d+)?$")
BACKUP_ZIP_RE = re.compile(
    r"^gstone-hardware-audit-(?:auto-)?\d{8}-\d{6}(?:-\d+)?\.zip$",
    re.IGNORECASE,
)
INVENTORY_NAME = "inventory.json"
PDF_NAME = "hardware-audit.pdf"


class BackupError(Exception):
    """Raised when a backup cannot be written or read."""


@dataclass(frozen=True)
class BackupEntry:
    path: Path
    kind: str
    stamp: str
    label: str
    item_count: int
    auto: bool


def backup_stamp(when: datetime | None = None) -> str:
    return (when or datetime.now()).strftime("%Y%m%d-%H%M%S")


def manual_backup_name(when: datetime | None = None) -> str:
    return f"{MANUAL_PREFIX}{backup_stamp(when)}.zip"


def auto_backup_name(when: datetime | None = None) -> str:
    return f"{AUTO_PREFIX}{backup_stamp(when)}.zip"


def ensure_backup_folder(folder: Path | None = None) -> Path:
    dest = Path(folder) if folder is not None else configured_backup_dir()
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def _unique_path(folder: Path, name: str) -> Path:
    dest = folder / name
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    pid = os.getpid()
    candidate = folder / f"{stem}-{pid}{suffix}"
    if not candidate.exists():
        return candidate
    index = 2
    while True:
        candidate = folder / f"{stem}-{pid}-{index}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def _chmod_private(path: Path) -> None:
    try:
        path.chmod(FILE_MODE)
    except OSError:
        pass


def _safe_zip_name(name: str) -> str | None:
    text = name.replace("\\", "/").lstrip("/")
    if not text or text.endswith("/"):
        return None
    parts = [part for part in text.split("/") if part and part != "."]
    if any(part == ".." for part in parts):
        return None
    return "/".join(parts)


def write_backup_zip(
    dest: Path,
    items: list[dict[str, Any]],
    *,
    include_pdf: bool = True,
) -> Path:
    """Write inventory and a PDF into one zip file."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    document = inventory_document(items)
    fd, tmp_name = tempfile.mkstemp(prefix=".gstone-hardware-audit-", suffix=".tmp", dir=str(dest.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with tempfile.TemporaryDirectory(prefix="gstone-hardware-backup-") as tmp:
            work = Path(tmp)
            inventory_file = work / INVENTORY_NAME
            inventory_file.write_text(
                json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            pdf_file = work / PDF_NAME
            if include_pdf:
                from gstone_hardware_audit.export import export_pdf

                export_pdf(pdf_file, items)
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.write(inventory_file, INVENTORY_NAME)
                if include_pdf and pdf_file.is_file():
                    archive.write(pdf_file, PDF_NAME)
        os.replace(tmp_path, dest)
        _chmod_private(dest)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return dest


def backup_list(
    items: list[dict[str, Any]],
    folder: Path | None = None,
    *,
    auto: bool = False,
) -> Path:
    dest_dir = ensure_backup_folder(folder)
    name = auto_backup_name() if auto else manual_backup_name()
    dest = _unique_path(dest_dir, name)
    return write_backup_zip(dest, items)


def auto_backup_enabled(settings: dict[str, Any] | None = None) -> bool:
    data = settings if settings is not None else load_json(ui_settings_path(), {})
    if not isinstance(data, dict):
        return True
    value = data.get("auto_backup", True)
    if isinstance(value, bool):
        return value
    text = str(value).strip().casefold()
    if text in {"0", "false", "no", "off"}:
        return False
    return True


def auto_backup_due(settings: dict[str, Any] | None = None, today: date | None = None) -> bool:
    if not auto_backup_enabled(settings):
        return False
    data = settings if settings is not None else load_json(ui_settings_path(), {})
    last = ""
    if isinstance(data, dict):
        last = str(data.get("auto_backup_last") or "").strip()
    current = today or date.today()
    if not last:
        return True
    try:
        previous = date.fromisoformat(last[:10])
    except ValueError:
        return True
    return previous < current


def prune_auto_backups(folder: Path | None = None, keep: int = AUTO_KEEP) -> list[Path]:
    dest = Path(folder) if folder is not None else configured_backup_dir()
    if not dest.is_dir():
        return []
    paths = [
        path
        for path in dest.glob(f"{AUTO_PREFIX}*.zip")
        if _regular_backup_file(path) and path.name.startswith(AUTO_PREFIX)
    ]
    ordered = sorted(paths, key=lambda path: (path.stat().st_mtime, path.name), reverse=True)
    dropped = ordered[max(0, keep) :]
    removed: list[Path] = []
    for path in dropped:
        try:
            path.unlink()
            removed.append(path)
        except OSError:
            pass
    return removed


def maybe_auto_backup(items: list[dict[str, Any]], settings: dict[str, Any] | None = None) -> Path | None:
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("GSTONE_TEST_AUTO_BACKUP"):
        return None
    from gstone_hardware_audit.demo import demo_mode

    if demo_mode():
        return None
    data = dict(settings) if isinstance(settings, dict) else load_json(ui_settings_path(), {})
    if not isinstance(data, dict):
        data = {}
    if not auto_backup_due(data):
        return None
    folder = configured_backup_dir()
    try:
        written = backup_list(items, folder, auto=True)
        prune_auto_backups(folder)
    except OSError:
        return None
    data["auto_backup_last"] = date.today().isoformat()
    if "auto_backup" not in data:
        data["auto_backup"] = True
    atomic_write_json(ui_settings_path(), data)
    return written


def _stamp_from_name(name: str) -> str:
    stem = Path(name).stem
    for prefix in (AUTO_PREFIX, MANUAL_PREFIX):
        if stem.startswith(prefix):
            rest = stem[len(prefix) :]
            match = STAMP_RE.match(rest)
            if match:
                return match.group(1)
    return ""


def _uk_stamp_label(stamp: str, path: Path) -> str:
    if stamp:
        try:
            parsed = datetime.strptime(stamp, "%Y%m%d-%H%M%S")
            return parsed.strftime("%d/%m/%Y %H:%M")
        except ValueError:
            pass
    try:
        parsed = datetime.fromtimestamp(path.stat().st_mtime)
        return parsed.strftime("%d/%m/%Y %H:%M")
    except OSError:
        return path.name


def _count_items_in_payload(payload: object) -> int:
    return len(items_from_document(payload))


def _regular_backup_file(path: Path) -> bool:
    try:
        return path.is_file() and not path.is_symlink()
    except OSError:
        return False


def inspect_backup(path: Path) -> BackupEntry | None:
    target = Path(path)
    if not _regular_backup_file(target):
        return None
    suffix = target.suffix.casefold()
    auto = target.name.startswith(AUTO_PREFIX)
    stamp = _stamp_from_name(target.name)
    try:
        if suffix == ".zip":
            payload = read_backup_payload(target)
            count = _count_items_in_payload(payload)
            kind = "Automatic backup" if auto else "Backup"
        elif suffix == ".json":
            payload = load_json(target, None)
            if payload is None:
                return None
            count = _count_items_in_payload(payload)
            kind = "Saved list"
        else:
            return None
    except (OSError, BackupError, zipfile.BadZipFile, json.JSONDecodeError):
        return None
    when = _uk_stamp_label(stamp, target)
    noun = "item" if count == 1 else "items"
    label = f"{when}  ·  {count} {noun}  ·  {kind}"
    return BackupEntry(
        path=target,
        kind=kind,
        stamp=stamp,
        label=label,
        item_count=count,
        auto=auto,
    )


def list_backups(folder: Path | None = None) -> list[BackupEntry]:
    dest = Path(folder) if folder is not None else configured_backup_dir()
    if not dest.is_dir():
        return []
    found: list[BackupEntry] = []
    try:
        entries = list(dest.iterdir())
    except OSError:
        return []
    for path in entries:
        if not _regular_backup_file(path):
            continue
        name = path.name
        if name.startswith("gstone-notes"):
            continue
        if path.suffix.casefold() == ".zip" and not (
            name.startswith(MANUAL_PREFIX) or BACKUP_ZIP_RE.match(name)
        ):
            continue
        if path.suffix.casefold() not in {".zip", ".json"}:
            continue
        if path.suffix.casefold() == ".json":
            payload = load_json(path, None)
            if not isinstance(payload, (dict, list)):
                continue
            if isinstance(payload, dict) and "items" not in payload:
                from gstone_hardware_audit.collector_format import is_collector_payload

                if not is_collector_payload(payload):
                    continue
        entry = inspect_backup(path)
        if entry is not None:
            found.append(entry)
    found.sort(key=lambda item: (item.stamp or "", item.path.stat().st_mtime, item.path.name), reverse=True)
    return found


def read_backup_payload(path: Path) -> object:
    target = Path(path)
    if not _regular_backup_file(target):
        raise BackupError("That file did not contain a saved list.")
    if target.suffix.casefold() == ".json":
        try:
            payload = json.loads(read_limited_bytes(target).decode("utf-8"))
        except OSError as exc:
            raise BackupError("That file did not contain a saved list.") from exc
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise BackupError("That file did not contain a saved list.") from exc
        if payload is None:
            raise BackupError("That file did not contain a saved list.")
        return payload
    if target.suffix.casefold() != ".zip":
        raise BackupError("Choose a backup zip or a saved JSON list.")
    try:
        with zipfile.ZipFile(target, "r") as archive:
            names = [_safe_zip_name(name) for name in archive.namelist()]
            inventory_name = INVENTORY_NAME if INVENTORY_NAME in archive.namelist() else ""
            if not inventory_name:
                for raw, safe in zip(archive.namelist(), names):
                    if safe and Path(safe).name == INVENTORY_NAME:
                        inventory_name = raw
                        break
            if not inventory_name:
                raise BackupError("That backup does not contain a saved list.")
            info = archive.getinfo(inventory_name)
            if info.file_size > MAX_UNTRUSTED_BYTES:
                raise BackupError("That backup is too large to read.")
            with archive.open(info) as handle:
                raw = handle.read(MAX_UNTRUSTED_BYTES + 1)
            if len(raw) > MAX_UNTRUSTED_BYTES:
                raise BackupError("That backup is too large to read.")
            payload = json.loads(raw.decode("utf-8"))
    except BackupError:
        raise
    except (OSError, zipfile.BadZipFile, UnicodeError, json.JSONDecodeError) as exc:
        raise BackupError("That backup could not be read.") from exc
    return payload


def items_from_backup(path: Path) -> list[dict[str, Any]]:
    payload = read_backup_payload(path)
    items = items_from_document(payload)
    if not items:
        from gstone_hardware_audit.collector_format import (
            CollectorFormatError,
            is_collector_payload,
            items_from_collector_document,
        )

        if is_collector_payload(payload):
            try:
                _document, items = items_from_collector_document(payload)
            except CollectorFormatError as exc:
                raise BackupError(str(exc)) from exc
    return items


def restore_replace(
    path: Path,
    current_items: list[dict[str, Any]],
    *,
    safety_folder: Path | None = None,
) -> list[dict[str, Any]]:
    """Replace the live list. A safety backup of the current list is written first."""
    incoming = items_from_backup(path)
    if current_items:
        backup_list(current_items, safety_folder, auto=False)
    atomic_write_json(inventory_path(), inventory_document(incoming))
    return incoming


def restore_merge(
    path: Path,
    current_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    incoming = items_from_backup(path)
    merged = merge_items(current_items, incoming)
    atomic_write_json(inventory_path(), inventory_document(merged))
    return merged
