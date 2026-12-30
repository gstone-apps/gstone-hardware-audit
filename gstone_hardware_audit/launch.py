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

"""Decide whether this launch should open the collector or the main app."""

from __future__ import annotations

import os
from pathlib import Path

COLLECTOR_APPIMAGE_PREFIX = "gstone-collector"
MAIN_APPIMAGE_PREFIX = "gstone-hardware-audit"
COLLECTOR_MARKER_NAME = "gstone-collector.json"


def appimage_path() -> Path | None:
    value = os.environ.get("APPIMAGE", "").strip()
    if not value:
        return None
    return Path(value)


def is_our_appimage_name(name: str) -> bool:
    lowered = Path(name).name.casefold()
    if not lowered.endswith(".appimage"):
        return False
    return lowered.startswith(COLLECTOR_APPIMAGE_PREFIX) or lowered.startswith(MAIN_APPIMAGE_PREFIX)


def our_appimage_path() -> Path | None:
    path = appimage_path()
    if path is None or not is_our_appimage_name(path.name):
        return None
    return path


def our_appdir() -> Path | None:
    if our_appimage_path() is None:
        return None
    value = os.environ.get("APPDIR", "").strip()
    if not value:
        return None
    return Path(value)


def is_collector_appimage_name(name: str) -> bool:
    lowered = Path(name).name.casefold()
    return lowered.startswith(COLLECTOR_APPIMAGE_PREFIX) and lowered.endswith(".appimage")


def collector_marker_present(folder: Path) -> bool:
    try:
        return (Path(folder) / COLLECTOR_MARKER_NAME).is_file()
    except OSError:
        return False


def wants_collector_mode(image: Path | None = None) -> bool:
    """True when the AppImage name or a marker file asks for the collector."""
    path = image if image is not None else our_appimage_path()
    if path is None:
        return False
    if is_collector_appimage_name(path.name):
        return True
    try:
        folder = path.resolve().parent
    except OSError:
        folder = path.parent
    return collector_marker_present(folder)
