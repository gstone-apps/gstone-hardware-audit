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

"""Shared gStone settings, including the backup folder used by Sticky Notes."""

from __future__ import annotations

import configparser
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

BACKUP_FOLDER_NAME = "GStone Backups"
BACKUP_TIP = (
    "Tip: choose a folder that is synced online (kDrive, Dropbox…) "
    "or a USB drive you keep away from the house."
)
CONFIG_INTRO = """\
# gStone settings.
# This file remembers where your notes and backups are kept, and a few choices you can change.
# Lines starting with # are notes. gStone leaves them as you wrote them.
# Change a value, save the file, and restart gStone.
"""
CONFIG_OPTION_ORDER = (
    "notes_dir",
    "backup_dir",
    "backup_every_days",
    "bullet_indent",
    "note_name_hint",
    "word_tags",
)
CONFIG_OPTION_COMMENTS = {
    "notes_dir": (
        "# Where your notes are kept on this computer. Keep this folder out of a synced drive.\n"
        "# Default: ~/.local/share/gstone\n"
        "# Example: notes_dir = ~/.local/share/gstone\n"
    ),
    "backup_dir": (
        "# Where backups are kept. A synced folder such as Documents is fine.\n"
        "# Default: ~/Documents/GStone Backups\n"
        "# Example: backup_dir = ~/Documents/GStone Backups\n"
    ),
    "backup_every_days": (
        "# Days between automatic backups. A whole number from 1 to 7. Default 7.\n"
        "# Example: backup_every_days = 7\n"
    ),
    "bullet_indent": (
        "# Spaces before each bullet. 0 = no indent, 3 = default, up to 8.\n"
        "# Example: bullet_indent = 0\n"
    ),
    "note_name_hint": (
        "# Faded Note Name on the first line of a new note. true or false. Default true.\n"
        "# Example: note_name_hint = false\n"
    ),
    "word_tags": (
        "# Tag a note whose first line is Name: text, such as Word: hello. true or false. Default false.\n"
        "# Example: word_tags = false\n"
    ),
}


def xdg_home(env_name: str, default: Path) -> Path:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return default
    path = Path(raw).expanduser()
    if not path.is_absolute():
        return default
    return path


def documents_dir() -> Path:
    """The user's Documents folder, from xdg-user-dir when it is available."""
    try:
        result = subprocess.run(
            ["xdg-user-dir", "DOCUMENTS"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        result = None
    if result is not None and result.returncode == 0:
        raw = (result.stdout or "").strip()
        if raw:
            path = Path(raw)
            if path != Path.home():
                return path
    return Path.home() / "Documents"


def default_backup_dir() -> Path:
    return documents_dir() / BACKUP_FOLDER_NAME


def default_notes_dir() -> Path:
    return xdg_home("XDG_DATA_HOME", Path.home() / ".local" / "share") / "gstone"


def config_path() -> Path:
    return xdg_home("XDG_CONFIG_HOME", Path.home() / ".config") / "gstone" / "config"


def display_configured_path(path: Path | str, home: Path | None = None) -> str:
    """Show a path as it was set. A link such as Documents is not followed."""
    home = Path.home() if home is None else home
    text = str(path).strip().replace("\\", "/")
    if not text:
        return ""
    if text == "~" or text.startswith("~/"):
        return text
    expanded = Path(text).expanduser()
    if not expanded.is_absolute():
        expanded = home / expanded
    try:
        relative = expanded.relative_to(home)
    except ValueError:
        return expanded.as_posix()
    shown = relative.as_posix()
    if shown == ".":
        return "~"
    return "~/" + shown


def settings_path(path: Path | str) -> str:
    """Store a settings folder as ~/... when it sits inside the home folder."""
    return display_configured_path(path)


def _assignment_pattern(key: str) -> re.Pattern[str]:
    return re.compile(rf"^[ \t]*{re.escape(key)}[ \t]*=[ \t]*.*$", re.MULTILINE)


def _parse_config_text(text: str) -> dict[str, str]:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read_string("[gstone]\n" + text)
    values: dict[str, str] = {}
    for section in parser.sections():
        for key, value in parser.items(section):
            values[key] = value
    return values


def read_shared_config() -> dict[str, str] | None:
    """Read the shared settings file. None when missing or unreadable."""
    path = config_path()
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    if not text.strip():
        return None
    if text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict):
            return None
        values: dict[str, str] = {}
        for key, value in data.items():
            if isinstance(key, str) and not key.startswith("_"):
                values[key] = "" if value is None else str(value)
        return values
    try:
        return _parse_config_text(text)
    except configparser.Error:
        return None


def configured_backup_dir() -> Path:
    """Backup folder from the shared settings, or the usual Documents folder."""
    from gstone_hardware_audit.demo import demo_mode
    from gstone_hardware_audit.storage import user_data_dir

    if demo_mode():
        return user_data_dir() / "backups"
    cfg = read_shared_config()
    if not cfg:
        return default_backup_dir()
    raw = str(cfg.get("backup_dir", "")).strip()
    if not raw:
        return default_backup_dir()
    return Path(raw).expanduser()


def backup_folder_label(path: Path | None = None) -> str:
    folder = configured_backup_dir() if path is None else path
    shown = display_configured_path(folder)
    return shown or str(folder)


def _config_default_text(key: str) -> str:
    if key == "notes_dir":
        return settings_path(default_notes_dir())
    if key == "backup_dir":
        return settings_path(default_backup_dir())
    if key == "backup_every_days":
        return "7"
    if key == "bullet_indent":
        return "3"
    if key == "note_name_hint":
        return "true"
    if key == "word_tags":
        return "false"
    return ""


def render_config(values: dict[str, str]) -> str:
    parts = [CONFIG_INTRO.rstrip("\n"), ""]
    written: set[str] = set()
    for key in CONFIG_OPTION_ORDER:
        if key not in values and key == "backup_every_days":
            continue
        value = values[key] if key in values else _config_default_text(key)
        parts.append(CONFIG_OPTION_COMMENTS[key].rstrip("\n"))
        parts.append(f"{key} = {value}")
        parts.append("")
        written.add(key)
    for key, value in values.items():
        if key in written or not isinstance(key, str) or key.startswith("_"):
            continue
        parts.append(f"{key} = {value}")
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not text.endswith("\n"):
        text += "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".config-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _upsert_config_line(text: str, key: str, value: str) -> str:
    """Replace one setting, or append it with its comments. Every other line stays."""
    line = f"{key} = {value}"
    pattern = _assignment_pattern(key)
    if pattern.search(text):
        return pattern.sub(lambda _match: line, text, count=1)
    if text and not text.endswith("\n"):
        text += "\n"
    if text and not text.endswith("\n\n"):
        text += "\n"
    comment = CONFIG_OPTION_COMMENTS.get(key, "")
    return text + comment + line + "\n"


def set_backup_dir(folder: Path) -> Path:
    """Remember the backup folder in the shared settings. Other keys stay as they are."""
    target = Path(folder).expanduser()
    stored = settings_path(target)
    path = config_path()
    if not path.is_file():
        values = {key: _config_default_text(key) for key in CONFIG_OPTION_ORDER}
        values["backup_dir"] = stored
        _atomic_write_text(path, render_config(values))
        return target
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise OSError("The shared settings file could not be read.") from exc
    if text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise OSError("The shared settings file could not be read.") from exc
        if not isinstance(data, dict):
            raise OSError("The shared settings file could not be read.")
        data["backup_dir"] = stored
        _atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        return target
    updated = _upsert_config_line(text, "backup_dir", stored)
    _atomic_write_text(path, updated)
    return target
