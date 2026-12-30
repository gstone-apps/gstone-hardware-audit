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

"""Flush saved files to a USB stick and eject it with udisksctl."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

from gstone_hardware_audit.collector_format import mount_record_for
from gstone_hardware_audit.launch import our_appdir, our_appimage_path

SAVED_EJECT_MESSAGE = (
    "Saved. Click Eject Stick, then wait for 'Safe to unplug' before removing it."
)
COLLECTOR_SAVED_EJECT_MESSAGE = (
    "Saved. Click Close & Eject, then wait for 'Safe to unplug' before removing it."
)
SAFE_TO_UNPLUG_OTHER = "Safe to unplug — take the stick to the other computer"
SAFE_TO_UNPLUG_MAIN = "Safe to unplug — take the stick back to your main computer"
SAFE_TO_UNPLUG_BACKUP = "Safe to unplug — you can remove the stick now."
EJECT_BUSY_MESSAGE = (
    "The stick could not be ejected because a file window is still open. "
    "Close any windows showing the stick, then click Eject Stick again."
)
EJECT_FAILED_MESSAGE = (
    "The stick could not be ejected. Close any windows showing the stick, "
    "then click Eject Stick again."
)
COLLECTOR_EJECT_FAILED_WINDOW = (
    "Couldn't eject — close any windows showing the stick and use your file manager's eject"
)
COLLECTOR_EJECT_FAILED_OTHER = "Couldn't eject — use your file manager's eject"
EJECT_BUTTON = "Eject Stick"
CLOSE_EJECT_BUTTON = "Close & Eject"
HELPER_START_FAILED_MESSAGE = (
    "The collector could not start the eject helper. "
    "Close the collector, then eject the stick from your file manager."
)
PREPARE_STICK_READY_MESSAGE = (
    "The stick is ready.\n\n"
    "Plug it into the other Linux computer, double-click gStone-Collector, "
    "click Save, eject, then bring it back and choose Import from Folder."
)
PREPARE_FOLDER_READY_MESSAGE = (
    "The collector folder is ready.\n\n"
    "On the other Linux computer, open that folder, double-click gStone-Collector, "
    "click Save, then bring it back and choose Import from Folder."
)

_MEDIA_PREFIXES = ("/run/media/", "/media/", "/run/user/")
_DEVICE_RE = re.compile(r"^/dev/[A-Za-z0-9._+-]+$")
_HELPER_PREFIX = "gstone-eject-"
HELPER_SCRIPT = r'''#!/bin/sh
# Wait for the collector to exit, then unmount and power off the USB stick.
# This file is copied off the stick so it can still run after the collector quits.

collector_pid=${1:-}
parent_pid=${2:-0}
partition=${3:-}
parent_disk=${4:-}
mountpoint=${5:-}
appimage=${6:-}
wait_steps=${GSTONE_EJECT_WAIT_STEPS:-150}
retry=${GSTONE_EJECT_RETRY:-15}
pause=${GSTONE_EJECT_SLEEP:-0.2}

notify() {
  message=$1
  if command -v notify-send >/dev/null 2>&1; then
    notify-send -a "gStone Hardware Audit" "gStone Hardware Audit Collector" "$message" >/dev/null 2>&1 || true
  fi
}

cleanup() {
  rm -f -- "$0"
}
trap cleanup EXIT

wait_pid() {
  pid=$1
  [ -n "$pid" ] || return 0
  [ "$pid" = "0" ] && return 0
  n=0
  while [ "$n" -lt "$wait_steps" ]; do
    if ! kill -0 "$pid" 2>/dev/null; then
      return 0
    fi
    n=$((n + 1))
    sleep "$pause"
  done
}

other_users() {
  mount=$1
  image=$2
  self=$$
  [ -n "$mount" ] || [ -n "$image" ] || return 1
  found=
  if command -v find >/dev/null 2>&1; then
    if [ -n "$mount" ] && [ -n "$image" ]; then
      found=$(find /proc -maxdepth 3 -type l \( -lname "$mount" -o -lname "$mount/*" -o -lname "$image" \) -print 2>/dev/null || true)
    elif [ -n "$mount" ]; then
      found=$(find /proc -maxdepth 3 -type l \( -lname "$mount" -o -lname "$mount/*" \) -print 2>/dev/null || true)
    else
      found=$(find /proc -maxdepth 3 -type l -lname "$image" -print 2>/dev/null || true)
    fi
    oldifs=$IFS
    IFS='
'
    for link in $found; do
      case "$link" in
        ''|/proc/"$self"/*) continue ;;
      esac
      IFS=$oldifs
      return 0
    done
    IFS=$oldifs
    return 1
  fi
  for proc in /proc/[0-9]*; do
    pid=${proc#/proc/}
    [ "$pid" = "$self" ] && continue
    cwd=$(readlink "$proc/cwd" 2>/dev/null || true)
    if [ -n "$mount" ]; then
      case "$cwd" in
        "$mount"|"$mount"/*) return 0 ;;
      esac
    fi
  done
  return 1
}

fail_eject() {
  if other_users "$mountpoint" "$appimage"; then
    notify "Couldn't eject — close any windows showing the stick and use your file manager's eject"
  else
    notify "Couldn't eject — use your file manager's eject"
  fi
  exit 1
}

wait_pid "$collector_pid"
wait_pid "$parent_pid"
sleep "$pause"

unmounted=0
n=0
while [ "$n" -lt "$retry" ]; do
  output=$(udisksctl unmount -b "$partition" --no-user-interaction 2>&1)
  status=$?
  case "$output" in
    *"not mounted"*|*"Not mounted"*)
      unmounted=1
      break
      ;;
  esac
  if [ "$status" -eq 0 ]; then
    unmounted=1
    break
  fi
  n=$((n + 1))
  sleep "$pause"
done

if [ "$unmounted" -ne 1 ]; then
  fail_eject
fi

udisksctl power-off -b "$parent_disk" --no-user-interaction >/dev/null 2>&1 || true
notify "Safe to unplug — take the stick back to your main computer"
exit 0
'''


class EjectError(Exception):
    """Plain-English USB eject problem."""


def _fsync_file(path: Path) -> None:
    flags = os.O_RDONLY
    try:
        fd = os.open(path, flags)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _fsync_dir(path: Path) -> None:
    flags = os.O_RDONLY
    if hasattr(os, "O_DIRECTORY"):
        flags |= os.O_DIRECTORY
    try:
        fd = os.open(path, flags)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def flush_saved_path(path: Path) -> None:
    """Write the saved file and its folder through to the drive, then sync."""
    target = Path(path)
    files: list[Path] = []
    folders: list[Path] = []
    try:
        if target.is_file():
            files.append(target)
            folders.append(target.parent)
        elif target.is_dir():
            folders.append(target)
            for child in target.iterdir():
                if child.is_file():
                    files.append(child)
                elif child.is_dir():
                    folders.append(child)
                    try:
                        for nested in child.iterdir():
                            if nested.is_file():
                                files.append(nested)
                    except OSError:
                        continue
    except OSError:
        if target.parent.exists():
            folders.append(target.parent)
    for file_path in files:
        _fsync_file(file_path)
    seen: set[Path] = set()
    for folder in folders:
        if folder in seen:
            continue
        seen.add(folder)
        _fsync_dir(folder)
    os.sync()


def _block_name(device: str) -> str:
    text = (device or "").strip()
    if text.startswith("/dev/"):
        return Path(text).name
    return ""


def parent_disk_name(block_name: str) -> str:
    name = (block_name or "").strip()
    if not name:
        return ""
    sys_path = Path("/sys/class/block") / name
    try:
        if (sys_path / "partition").exists():
            return sys_path.resolve().parent.name
    except OSError:
        pass
    if name.startswith("nvme") and "p" in name:
        return name.rsplit("p", 1)[0]
    if name[-1:].isdigit() and not name.startswith("mmcblk"):
        return name.rstrip("0123456789")
    if name.startswith("mmcblk") and "p" in name:
        return name.rsplit("p", 1)[0]
    return name


def _sysfs_flag(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _disk_looks_usb_or_removable(disk_name: str) -> bool:
    if not disk_name:
        return False
    if _sysfs_flag(Path("/sys/block") / disk_name / "removable") == "1":
        return True
    try:
        resolved = str((Path("/sys/block") / disk_name / "device").resolve())
    except OSError:
        resolved = ""
    return "/usb" in resolved.casefold()


def path_is_on_removable_drive(
    path: Path,
    *,
    mountinfo_text: str | None = None,
) -> bool:
    """True when the path sits on a USB stick or other removable drive."""
    _fstype, _opts, mountpoint, source = mount_record_for(path, mountinfo_text=mountinfo_text)
    mount = mountpoint or ""
    if mount.startswith("/run/media/") or mount.startswith("/media/"):
        return True
    if mount.startswith("/run/user/") and "/gvfs/" in mount:
        return True
    block = _block_name(source)
    if not block:
        return False
    return _disk_looks_usb_or_removable(parent_disk_name(block) or block)


def devices_for_path(
    path: Path,
    *,
    mountinfo_text: str | None = None,
) -> tuple[str, str]:
    """Return (partition device, parent disk device) for a saved path."""
    _fstype, _opts, _mount, source = mount_record_for(path, mountinfo_text=mountinfo_text)
    block = _block_name(source)
    if not block:
        raise EjectError(EJECT_FAILED_MESSAGE)
    disk = parent_disk_name(block) or block
    partition = source if source.startswith("/dev/") else f"/dev/{block}"
    parent = f"/dev/{disk}"
    return partition, parent


def _udisks_output(result: subprocess.CompletedProcess[str]) -> str:
    return f"{result.stdout or ''}\n{result.stderr or ''}"


def _looks_busy(text: str) -> bool:
    lowered = (text or "").casefold()
    needles = (
        "busy",
        "in use",
        "target is busy",
        "device is busy",
        "busy device",
    )
    return any(needle in lowered for needle in needles)


def eject_drive_for_path(
    path: Path,
    *,
    mountinfo_text: str | None = None,
    runner=None,
) -> None:
    """Unmount and power off the drive that holds this path."""
    partition, parent = devices_for_path(path, mountinfo_text=mountinfo_text)
    if not _valid_device(partition) or not _valid_device(parent):
        raise EjectError(EJECT_FAILED_MESSAGE)
    run = runner or subprocess.run
    try:
        unmount = run(
            ["udisksctl", "unmount", "-b", partition, "--no-user-interaction"],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        raise EjectError(EJECT_FAILED_MESSAGE) from exc
    unmount_text = _udisks_output(unmount)
    if unmount.returncode != 0 and "not mounted" not in unmount_text.casefold():
        if _looks_busy(unmount_text):
            raise EjectError(EJECT_BUSY_MESSAGE)
        raise EjectError(EJECT_FAILED_MESSAGE)
    try:
        power = run(
            ["udisksctl", "power-off", "-b", parent, "--no-user-interaction"],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        raise EjectError(EJECT_FAILED_MESSAGE) from exc
    if power.returncode != 0:
        power_text = _udisks_output(power)
        if _looks_busy(power_text):
            raise EjectError(EJECT_BUSY_MESSAGE)
        # Unmount already succeeded, so the stick can still be removed.
        return


def mountpoint_for_path(path: Path, *, mountinfo_text: str | None = None) -> str:
    _fstype, _opts, mountpoint, _source = mount_record_for(path, mountinfo_text=mountinfo_text)
    return mountpoint or ""


def _path_is_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def _avoid_mount_for_helper(stick_path: Path, *, mountinfo_text: str | None = None) -> str:
    """Return the stick mount to keep the helper off, if this path is on a stick."""
    mountpoint = mountpoint_for_path(stick_path, mountinfo_text=mountinfo_text)
    if not mountpoint or mountpoint == "/":
        return ""
    if path_is_on_removable_drive(stick_path, mountinfo_text=mountinfo_text):
        return mountpoint
    if mountpoint.startswith("/run/media/") or mountpoint.startswith("/media/"):
        return mountpoint
    if mountpoint.startswith("/run/user/") and "/gvfs/" in mountpoint:
        return mountpoint
    return ""


def eject_helper_dir(
    stick_path: Path,
    *,
    mountinfo_text: str | None = None,
) -> Path:
    """Pick a private writable folder that is not on the stick or inside the AppImage."""
    blocked: list[Path] = []
    mountpoint = _avoid_mount_for_helper(stick_path, mountinfo_text=mountinfo_text)
    if mountpoint:
        blocked.append(Path(mountpoint))
    appdir = our_appdir()
    if appdir is not None:
        blocked.append(appdir)
    candidates: list[str] = []
    for value in (
        os.environ.get("XDG_RUNTIME_DIR", ""),
        "/tmp",
        tempfile.gettempdir(),
        str(Path.home()),
    ):
        text = (value or "").strip()
        if text and text not in candidates:
            candidates.append(text)
    for candidate in candidates:
        directory = Path(candidate)
        try:
            resolved = directory.resolve()
        except OSError:
            continue
        if not resolved.is_dir() or not os.access(resolved, os.W_OK | os.X_OK):
            continue
        if any(_path_is_inside(resolved, root) for root in blocked):
            continue
        return resolved
    raise EjectError(HELPER_START_FAILED_MESSAGE)


def helper_environment() -> dict[str, str]:
    """Host environment so udisksctl and notify-send are not tied to the AppImage."""
    env = os.environ.copy()
    env.pop("LD_LIBRARY_PATH", None)
    env.pop("APPDIR", None)
    env.pop("APPIMAGE", None)
    env.pop("ARGV0", None)
    path = env.get("PATH", "")
    prefix = "/usr/bin:/bin:/usr/sbin:/sbin"
    env["PATH"] = f"{prefix}:{path}" if path else prefix
    return env


def _valid_device(device: str) -> bool:
    return bool(_DEVICE_RE.fullmatch(device or ""))


def write_eject_helper_script(
    stick_path: Path,
    *,
    mountinfo_text: str | None = None,
    temp_dir: Path | None = None,
) -> Path:
    """Copy the eject helper to a private temp file that does not live on the stick."""
    directory = Path(temp_dir) if temp_dir is not None else eject_helper_dir(
        stick_path, mountinfo_text=mountinfo_text
    )
    fd, tmp_name = tempfile.mkstemp(prefix=_HELPER_PREFIX, suffix=".sh", dir=str(directory))
    path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o700)
    except OSError:
        os.close(fd)
        try:
            path.unlink()
        except OSError:
            pass
        raise
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(HELPER_SCRIPT)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        try:
            path.unlink()
        except OSError:
            pass
        raise
    mountpoint = _avoid_mount_for_helper(stick_path, mountinfo_text=mountinfo_text)
    if mountpoint and _path_is_inside(path, Path(mountpoint)):
        try:
            path.unlink()
        except OSError:
            pass
        raise EjectError(HELPER_START_FAILED_MESSAGE)
    return path


def _launch_eject_helper(command: list[str], env: dict[str, str]) -> None:
    subprocess.Popen(
        command,
        cwd="/",
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        start_new_session=True,
    )


def start_close_and_eject(
    path: Path,
    *,
    collector_pid: int | None = None,
    parent_pid: int | None = None,
    mountinfo_text: str | None = None,
    temp_dir: Path | None = None,
    launcher=None,
) -> Path:
    """Start a detached helper that ejects the stick after the collector exits."""
    partition, parent = devices_for_path(path, mountinfo_text=mountinfo_text)
    if not _valid_device(partition) or not _valid_device(parent):
        raise EjectError(HELPER_START_FAILED_MESSAGE)
    mountpoint = mountpoint_for_path(path, mountinfo_text=mountinfo_text)
    pid = int(os.getpid() if collector_pid is None else collector_pid)
    wait_parent = 0
    if parent_pid is not None:
        wait_parent = int(parent_pid)
    elif our_appimage_path() is not None:
        wait_parent = int(os.getppid())
    appimage = ""
    image = our_appimage_path()
    if image is not None:
        appimage = str(image)
    try:
        script = write_eject_helper_script(
            path, mountinfo_text=mountinfo_text, temp_dir=temp_dir
        )
    except OSError as exc:
        raise EjectError(HELPER_START_FAILED_MESSAGE) from exc
    command = [
        "setsid",
        str(script),
        str(pid),
        str(wait_parent),
        partition,
        parent,
        mountpoint,
        appimage,
    ]
    launch = launcher or _launch_eject_helper
    try:
        launch(command, helper_environment())
    except OSError as exc:
        try:
            script.unlink()
        except OSError:
            pass
        raise EjectError(HELPER_START_FAILED_MESSAGE) from exc
    return script


def processes_using_stick(
    mountpoint: str,
    *,
    appimage: str = "",
    ignore_pids: set[int] | None = None,
) -> set[int]:
    """Return PIDs that still have the stick mount or AppImage open."""
    ignored = set(ignore_pids or ())
    found: set[int] = set()
    proc_root = Path("/proc")
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid in ignored:
            continue
        if _pid_uses_stick(entry, mountpoint, appimage):
            found.add(pid)
    return found


def _pid_uses_stick(proc: Path, mountpoint: str, appimage: str) -> bool:
    targets: list[str] = []
    for name in ("cwd", "exe"):
        try:
            targets.append(os.readlink(proc / name))
        except OSError:
            continue
    fd_dir = proc / "fd"
    try:
        for fd in fd_dir.iterdir():
            try:
                targets.append(os.readlink(fd))
            except OSError:
                continue
    except OSError:
        pass
    for target in targets:
        if _target_uses_stick(target, mountpoint, appimage):
            return True
    return False


def _target_uses_stick(target: str, mountpoint: str, appimage: str) -> bool:
    text = target or ""
    if appimage and text == appimage:
        return True
    mount = mountpoint or ""
    if not mount:
        return False
    return text == mount or text.startswith(mount.rstrip("/") + "/")
