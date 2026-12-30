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

"""Collect hardware serial numbers from this Linux machine."""

from __future__ import annotations

import json
import os
import re
import socket
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from gstone_hardware_audit.launch import our_appdir, our_appimage_path
from gstone_hardware_audit.inventory import (
    SOURCE_LOCAL,
    blank_item,
    clean_text,
    is_internal_usb_part,
    is_placeholder_serial,
    relink_parents,
    uk_today,
    usb_id_from_details,
    useful_bluetooth_mac,
    useful_mac,
    utc_now,
)

NEEDS_ADMIN = "Needs admin prompt"
NEEDS_ADMIN_HINT = (
    "Serial needs an admin password. Use Read & Add Serial Number and enter "
    "your password when asked."
)

PNP_VENDORS = {
    "LEN": "Lenovo",
    "DEL": "Dell",
    "SAM": "Samsung",
    "SDC": "Samsung",
    "GSM": "LG",
    "LGD": "LG",
    "ACI": "Asus",
    "AUS": "Asus",
    "ACR": "Acer",
    "HWP": "HP",
    "HPN": "HP",
    "BNQ": "BenQ",
    "PHL": "Philips",
    "SNY": "Sony",
    "APP": "Apple",
    "VSC": "ViewSonic",
    "AOC": "AOC",
    "IVM": "Iiyama",
    "NEC": "NEC",
    "SHP": "Sharp",
    "AUO": "AU Optronics",
    "BOE": "BOE",
    "CMN": "Chi Mei",
    "CMI": "Chi Mei",
    "MEI": "Panasonic",
    "ENC": "Eizo",
    "FUS": "Fujitsu",
    "HIT": "Hitachi",
    "TSB": "Toshiba",
    "VIZ": "Vizio",
    "MSI": "MSI",
    "GBT": "Gigabyte",
    "HSL": "Hansol",
    "HEI": "Hyundai",
    "CPL": "Compal",
    "LPL": "LG Philips",
    "SEC": "Seiko Epson",
    "EPI": "Envision",
    "PTS": "ProView",
    "IBM": "IBM",
    "CPQ": "Compaq",
}

SKIP_NET_PREFIXES = ("lo", "tailscale", "docker", "veth", "br-", "virbr", "wg")
SKIP_DISK_PREFIXES = ("loop", "zram", "ram", "sr", "fd")
MMC_MANFIDS = {
    "0x000001": "Panasonic",
    "0x000002": "Kingston",
    "0x000003": "SanDisk",
    "0x000011": "Toshiba",
    "0x000013": "Micron",
    "0x000015": "Samsung",
    "0x00001b": "Samsung",
    "0x00001d": "ADATA",
    "0x000027": "Phison",
    "0x000028": "Lexar",
    "0x000031": "Silicon Power",
    "0x000041": "Kingston",
    "0x000045": "SanDisk",
    "0x000070": "Kingston",
    "0x000074": "Transcend",
    "0x000076": "Patriot",
    "0x000082": "Sony",
    "0x00009c": "Angelbird",
}
CARD_READER_MARKERS = ("sd/mmc", "sdmmc", "ms pro", "card reader", "sd card", "mmc/sd")
OEM_SERIALS = {
    "to be filled by o.e.m.",
    "to be filled by oem",
    "default string",
    "none",
    "0",
    "system serial number",
    "not specified",
}
JUNK_USB_SERIALS = {"0001", "0000", "1234567890", "200901010001"}
DRIVE_MAKE_PREFIXES = (
    ("WDC", "Western Digital"),
    ("WD", "Western Digital"),
    ("SAMSUNG", "Samsung"),
    ("KINGSTON", "Kingston"),
    ("SANDISK", "SanDisk"),
    ("TOSHIBA", "Toshiba"),
    ("KIOXIA", "Kioxia"),
    ("SABRENT", "Sabrent"),
    ("SKHYNIX", "SK hynix"),
    ("SK HYNIX", "SK hynix"),
    ("INTEL", "Intel"),
    ("CRUCIAL", "Crucial"),
    ("SEAGATE", "Seagate"),
    ("HGST", "HGST"),
    ("HITACHI", "HGST"),
    ("MICRON", "Micron"),
    ("FIKWOT", "FIKWOT"),
    ("CT", "Crucial"),
    ("ST", "Seagate"),
)
BLANK_DRIVE_MAKES = {"TSA", "ATA", "NVME", "USB", "GENERIC", "STORAGE"}
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
BLUETOOTH_ICON_TYPES = {
    "audio-headset": "Headset",
    "audio-headphones": "Headphones",
    "audio-card": "Speaker",
    "audio-speakers": "Speaker",
    "input-mouse": "Mouse",
    "input-keyboard": "Keyboard",
    "input-gaming": "Gamepad",
    "input-tablet": "Tablet",
    "phone": "Phone",
    "computer": "Computer",
    "camera-photo": "Camera",
    "camera-video": "Camera",
    "printer": "Printer",
    "scanner": "Scanner",
    "video-display": "Display",
    "multimedia-player": "Media player",
}
BLUETOOTH_MISSING_MARKERS = (
    "failed to connect",
    "no default controller",
    "no controllers available",
    "org.bluez.error",
)
USB_INPUT_BUS = "0003"
BUILTIN_INPUT_BUSES = {"0000", "0005", "0010", "0011", "0018", "0019"}
BUILTIN_INPUT_MARKERS = (
    "at translated set 2 keyboard",
    "translated set 2",
    "touchpad",
    "touch pad",
    "hotkey",
    "lid switch",
    "power button",
    "sleep button",
    "video bus",
    "pc speaker",
    "hdmi/dp",
    "headphone",
    "audio jack",
    "wireless radio control",
    "wmi hotkeys",
)
INPUT_SUBDEVICE_SUFFIXES = (
    " consumer control",
    " system control",
)
KEYBOARD_MOUSE_WORDS = (
    "keyboard",
    "mouse",
    "receiver",
    "2.4g",
    "unifying",
    "bolt",
    "trackball",
    "dongle",
)
WIRELESS_MARKERS = ("2.4g", "receiver", "unifying", "bolt", "dongle", "wireless", " rf")
WIRELESS_COMBO_MODEL = "Wireless keyboard & mouse set (2.4G receiver)"
LOGITECH_VENDOR = "046d"
LOGITECH_RECEIVER_IDS = {
    "c517",
    "c518",
    "c51a",
    "c51b",
    "c521",
    "c525",
    "c526",
    "c52b",
    "c52e",
    "c52f",
    "c531",
    "c532",
    "c534",
    "c537",
    "c539",
    "c53a",
    "c53f",
    "c541",
    "c545",
    "c547",
    "c548",
    "c54d",
}
USB_SYSFS_RE = re.compile(r"/usb\d+/([^/]+)/", re.I)
LSUSB_RE = re.compile(
    r"ID\s+([0-9a-f]{4}):([0-9a-f]{4})\s+(.*)$",
    re.I,
)

SERIAL_HELPER_NAME = "gstone-read-serials"
SERIAL_HELPER_COPY_PREFIX = "gstone-read-serials-"
DMIDECODE_PATHS = ("/usr/sbin/dmidecode", "/usr/bin/dmidecode")
CAT_PATHS = ("/usr/bin/cat", "/bin/cat")
SYSFS_SERIAL_PATHS = (
    "/sys/class/dmi/id/product_serial",
    "/sys/class/dmi/id/board_serial",
    "/sys/firmware/devicetree/base/serial-number",
)
PASSWORD_PROMPT_MESSAGE = (
    "Your computer will now ask for your password so the serial numbers can be read. "
    "Nothing else is changed."
)
PKEXEC_DISMISSED_MESSAGE = (
    "The password prompt was cancelled, so the PC serial number was not read. "
    "Nothing else was changed."
)
PKEXEC_FAILED_MESSAGE = (
    "The password prompt failed, so the PC serial number was not read. "
    "Nothing else was changed."
)
PKEXEC_MISSING_MESSAGE = (
    "This computer cannot show the admin password prompt because pkexec is missing, "
    "so the PC serial number was not read."
)
PKEXEC_TIMEOUT_MESSAGE = (
    "The password prompt timed out, so the PC serial number was not read. "
    "Nothing else was changed."
)
ACCOUNT_LOCKED_MESSAGE = (
    "This account is locked, so the password prompt could not read the PC serial number. "
    "Unlock the account and try again. Nothing else was changed."
)
HELPER_MISSING_MESSAGE = (
    "The serial-number helper is missing, so the PC serial number was not read."
)
HELPER_COPY_FAILED_MESSAGE = (
    "The serial-number helper could not be copied to a private temporary file, "
    "so the PC serial number was not read."
)
SERIAL_EMPTY_AFTER_ADMIN_MESSAGE = (
    "The password was accepted, but this computer did not report a serial number."
)

_last_admin_serial_error = ""


def serial_helper_path() -> Path | None:
    candidates: list[Path] = []
    env_root = os.environ.get("GSTONE_COLLECTOR_ROOT", "").strip()
    if env_root:
        candidates.append(Path(env_root) / SERIAL_HELPER_NAME)
    appdir = our_appdir()
    if appdir is not None:
        candidates.append(appdir / "opt" / "app" / SERIAL_HELPER_NAME)
    candidates.append(Path(__file__).resolve().parent / SERIAL_HELPER_NAME)
    candidates.append(Path(__file__).resolve().parents[1] / SERIAL_HELPER_NAME)
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            return resolved
    return None


def last_admin_serial_error() -> str:
    return _last_admin_serial_error


def clear_admin_serial_error() -> None:
    global _last_admin_serial_error
    _last_admin_serial_error = ""


def _set_admin_serial_error(message: str) -> None:
    global _last_admin_serial_error
    _last_admin_serial_error = message


def _path_is_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def _root_owned_executable(candidates: tuple[str, ...]) -> Path | None:
    """Return a root-owned, non-writable system binary from the candidate list."""
    for raw in candidates:
        path = Path(raw)
        try:
            target = path.resolve() if path.is_symlink() else path
            info = target.lstat()
        except OSError:
            continue
        if not stat.S_ISREG(info.st_mode):
            continue
        if info.st_uid != 0:
            continue
        if stat.S_IMODE(info.st_mode) & 0o022:
            continue
        if not os.access(target, os.X_OK):
            continue
        return target
    return None


def serial_helper_copy_dir() -> str:
    """Pick a 0700 folder under XDG_RUNTIME_DIR, outside any AppImage mount."""
    runtime = (os.environ.get("XDG_RUNTIME_DIR") or "").strip()
    if not runtime:
        raise OSError("No private runtime folder is available for the serial helper.")
    directory = Path(runtime)
    try:
        resolved = directory.resolve()
    except OSError as exc:
        raise OSError("No private runtime folder is available for the serial helper.") from exc
    if not resolved.is_dir() or not os.access(resolved, os.W_OK | os.X_OK):
        raise OSError("No private runtime folder is available for the serial helper.")
    blocked = our_appdir()
    if blocked is not None and _path_is_inside(resolved, blocked):
        raise OSError("No private runtime folder is available for the serial helper.")
    private = Path(tempfile.mkdtemp(prefix="gstone-serial-", dir=str(resolved)))
    os.chmod(private, 0o700)
    info = private.lstat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        try:
            private.rmdir()
        except OSError:
            pass
        raise OSError("The serial helper folder is not a private directory owned by this user.")
    return str(private)


def copy_serial_helper_for_admin(helper: Path) -> Path:
    """Copy the helper into a 0700 mkdtemp folder that root can read after pkexec."""
    data = Path(helper).read_bytes()
    folder = Path(serial_helper_copy_dir())
    fd, tmp_name = tempfile.mkstemp(prefix=SERIAL_HELPER_COPY_PREFIX, dir=str(folder))
    path = Path(tmp_name)
    try:
        written = 0
        while written < len(data):
            written += os.write(fd, data[written:])
        os.fchmod(fd, 0o700)
    except Exception:
        os.close(fd)
        path.unlink(missing_ok=True)
        try:
            folder.rmdir()
        except OSError:
            pass
        raise
    os.close(fd)
    info = path.lstat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        path.unlink(missing_ok=True)
        try:
            folder.rmdir()
        except OSError:
            pass
        raise OSError("The serial helper copy is not a private file owned by this user.")
    blocked = our_appdir()
    if blocked is not None and _path_is_inside(path, blocked):
        path.unlink(missing_ok=True)
        try:
            folder.rmdir()
        except OSError:
            pass
        raise OSError("The serial helper copy is still inside the AppImage mount.")
    return path


def admin_serial_commands() -> list[list[str]]:
    """pkexec root-owned system binaries so no user-owned helper copy is needed."""
    commands: list[list[str]] = []
    cat = _root_owned_executable(CAT_PATHS)
    if cat is not None:
        for sysfs in SYSFS_SERIAL_PATHS:
            if Path(sysfs).exists():
                commands.append(["pkexec", str(cat), sysfs])
    dmidecode = _root_owned_executable(DMIDECODE_PATHS)
    if dmidecode is not None:
        commands.append(["pkexec", str(dmidecode), "-s", "system-serial-number"])
    return commands


def admin_serial_command(helper: Path | None = None) -> list[str] | None:
    if helper is not None:
        return ["pkexec", str(helper)]
    commands = admin_serial_commands()
    if commands:
        return commands[0]
    target = serial_helper_path()
    if target is None:
        return None
    return ["pkexec", str(target)]


def host_process_env() -> dict[str, str]:
    """Environment for host tools started from an AppImage."""
    env = os.environ.copy()
    orig_lib = env.get("LD_LIBRARY_PATH_ORIG")
    if orig_lib is not None:
        if orig_lib:
            env["LD_LIBRARY_PATH"] = orig_lib
        else:
            env.pop("LD_LIBRARY_PATH", None)
    elif our_appimage_path() is not None or our_appdir() is not None:
        env.pop("LD_LIBRARY_PATH", None)
    orig_preload = env.get("LD_PRELOAD_ORIG")
    if orig_preload is not None:
        if orig_preload:
            env["LD_PRELOAD"] = orig_preload
        else:
            env.pop("LD_PRELOAD", None)
    elif our_appimage_path() is not None or our_appdir() is not None:
        env.pop("LD_PRELOAD", None)
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    return env


def run_args(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        shell=False,
        check=False,
        timeout=timeout,
        env=host_process_env(),
    )


def read_text(path: Path | str) -> str:
    try:
        data = Path(path).read_bytes()
    except OSError:
        return ""
    return data.replace(b"\x00", b"").decode("utf-8", "replace").strip()


def useful_serial(value: object) -> str:
    text = clean_text(value)
    if not text:
        return ""
    if text.casefold() in OEM_SERIALS or is_placeholder_serial(text):
        return ""
    return text


def useful_usb_serial(value: object) -> str:
    serial = useful_serial(value)
    if serial.casefold() in JUNK_USB_SERIALS:
        return ""
    return serial


def _brand_word(value: object) -> str:
    text = clean_text(value).rstrip("-_.").strip()
    if not text:
        return ""
    word = text.replace("_", " ").split()[0].rstrip("-_.").strip()
    if word.upper() in BLANK_DRIVE_MAKES:
        return ""
    return word


def infer_drive_make(vendor: object, model: object) -> str:
    vendor_text = clean_text(vendor).rstrip("-_.").strip()
    if vendor_text.casefold() in {"ata", "nvme", "usb", "generic"}:
        vendor_text = ""
    model_text = clean_text(model)
    combined = f"{vendor_text} {model_text}".strip()
    upper = combined.upper()
    compact = upper.replace(" ", "").replace("_", "")
    model_compact = model_text.upper().replace(" ", "").replace("_", "")
    vendor_compact = vendor_text.upper().replace(" ", "").replace("_", "")
    if model_compact.startswith("TSA") or vendor_compact.startswith("TSA"):
        return ""
    for prefix, brand in DRIVE_MAKE_PREFIXES:
        token = prefix.replace(" ", "")
        for candidate in (compact, vendor_compact, model_compact):
            if not candidate.startswith(token):
                continue
            rest = candidate[len(token) :]
            if token in {"ST", "CT", "WD"} and rest and not rest[0].isdigit():
                continue
            return brand
    brand = _brand_word(vendor_text)
    if brand:
        return brand
    return ""


def clean_usb_manufacturer(value: object) -> str:
    text = clean_text(value).rstrip("-_.").strip()
    if text.isdigit():
        return ""
    if text.casefold() in {"generic", "linux"}:
        return ""
    return text


def format_capacity(size_bytes: int) -> str:
    if size_bytes <= 0:
        return ""
    tb = 1000 ** 4
    gb = 1000 ** 3
    mb = 1000 ** 2
    if size_bytes >= tb:
        value = size_bytes / tb
        return f"{value:.1f} TB"
    if size_bytes >= gb:
        value = size_bytes / gb
        if abs(value - round(value)) < 0.5:
            return f"{round(value):.0f} GB"
        return f"{value:.1f} GB"
    if size_bytes >= mb:
        return f"{size_bytes / mb:.0f} MB"
    return f"{size_bytes} B"


def format_ram_gb(mem_kb: int) -> str:
    gb = mem_kb / (1024 * 1024)
    rounded = round(gb)
    if abs(gb - rounded) < 0.15:
        return f"{rounded} GB"
    return f"{gb:.1f} GB"


def connection_label(tran: object, name: str = "") -> str:
    text = clean_text(tran).casefold()
    mapping = {
        "nvme": "NVMe",
        "sata": "SATA",
        "ata": "SATA",
        "usb": "USB",
        "sas": "SAS",
        "spi": "SPI",
    }
    if text in mapping:
        return mapping[text]
    if name.startswith("nvme"):
        return "NVMe"
    if name.startswith("mmcblk") or text in {"mmc", "emmc"}:
        return "eMMC"
    if name.startswith("sd"):
        return "SATA"
    return clean_text(tran).upper()


def parse_cpu_model(cpuinfo: str) -> str:
    for line in cpuinfo.splitlines():
        if line.lower().startswith("model name") or line.lower().startswith("cpu model"):
            return clean_text(line.split(":", 1)[-1])
        if line.lower().startswith("hardware"):
            hardware = clean_text(line.split(":", 1)[-1])
            if hardware:
                return hardware
    return ""


def parse_mem_total_kb(meminfo: str) -> int:
    for line in meminfo.splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1])
    return 0


def _edid_manufacturer(edid: bytes) -> str:
    if len(edid) < 10:
        return ""
    word = (edid[8] << 8) | edid[9]
    letters = []
    for shift in (10, 5, 0):
        code = (word >> shift) & 0x1F
        if code == 0:
            return ""
        letters.append(chr(code + 64))
    pnp = "".join(letters)
    return PNP_VENDORS.get(pnp, pnp)


def _edid_descriptor_text(block: bytes) -> str:
    raw = block[5:18]
    text = raw.split(b"\n", 1)[0].split(b"\x00", 1)[0]
    return text.decode("ascii", "replace").strip()


def parse_edid(edid: bytes) -> dict[str, str] | None:
    """Parse a monitor EDID blob into make, model, and serial."""
    if not edid or len(edid) < 128:
        return None
    if edid[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return None
    make = _edid_manufacturer(edid)
    model = ""
    serial = ""
    unspecified: list[str] = []
    numeric = int.from_bytes(edid[12:16], "little")
    for offset in (54, 72, 90, 108):
        block = edid[offset : offset + 18]
        if len(block) < 18:
            continue
        if block[0] != 0 or block[1] != 0:
            continue
        kind = block[3]
        text = _edid_descriptor_text(block)
        if kind == 0xFC and text:
            model = text
        elif kind == 0xFF and text:
            serial = text
        elif kind == 0xFE and text:
            unspecified.append(text)
    if not model and unspecified:
        model = max(unspecified, key=len)
    if not serial and numeric:
        serial = str(numeric)
    if not make and not model and not serial:
        return None
    return {
        "make": make,
        "model": model,
        "serial": useful_serial(serial),
    }


def skip_block_device(name: str) -> bool:
    lowered = clean_text(name).casefold()
    if not lowered:
        return True
    if any(lowered.startswith(prefix) for prefix in SKIP_DISK_PREFIXES):
        return True
    if "rpmb" in lowered:
        return True
    if lowered.startswith("mmcblk") and "boot" in lowered:
        return True
    return False


def mmc_manfid_make(manfid: object) -> str:
    text = clean_text(manfid).casefold()
    if not text:
        return ""
    if not text.startswith("0x"):
        try:
            text = hex(int(text, 16) if any(ch in text for ch in "abcdef") else int(text))
        except ValueError:
            text = f"0x{text}"
    padded = text if text.startswith("0x") else f"0x{text}"
    try:
        padded = f"0x{int(padded, 16):06x}"
    except ValueError:
        return MMC_MANFIDS.get(text, "")
    return MMC_MANFIDS.get(padded, "")


def read_mmc_sysfs(name: str, block_root: Path | None = None) -> dict[str, str]:
    root = (block_root or Path("/sys/block")) / name / "device"
    return {
        "serial": useful_serial(read_text(root / "serial")),
        "name": clean_text(read_text(root / "name")),
        "manfid": clean_text(read_text(root / "manfid")),
    }


def collect_mmc_info(block_root: Path | None = None) -> dict[str, dict[str, str]]:
    root = block_root or Path("/sys/block")
    found: dict[str, dict[str, str]] = {}
    if not root.is_dir():
        return found
    try:
        entries = list(root.iterdir())
    except OSError:
        return found
    for entry in entries:
        name = entry.name
        if not name.startswith("mmcblk") or skip_block_device(name):
            continue
        found[name] = read_mmc_sysfs(name, root)
    return found


def is_card_reader_disk(vendor: object, model: object, tran: object, name: str = "") -> bool:
    blob = f"{clean_text(vendor)} {clean_text(model)} {clean_text(name)}".casefold()
    transport = clean_text(tran).casefold()
    if name.casefold().startswith("mmcblk"):
        return False
    if transport and transport not in {"usb"}:
        return False
    return any(marker in blob for marker in CARD_READER_MARKERS)


def tidy_drive_identity(
    make: object,
    model: object,
    details: object = "",
    tran: object = "",
    name: str = "",
) -> tuple[str, str, str]:
    make_text = clean_text(make).rstrip("-_.").strip()
    model_text = clean_text(model)
    details_text = clean_text(details)
    if make_text.casefold() in {"generic", "ata", "usb"}:
        make_text = ""
    if is_card_reader_disk(make_text or make, model_text, tran, name):
        capacity = ""
        if details_text:
            capacity = details_text.split("·", 1)[0].strip()
        if not capacity:
            capacity = ""
        make_text = "Card reader"
        model_text = f"SD card ({capacity})" if capacity else "SD card"
    return make_text, model_text, details_text


def parse_lsblk_disks(
    payload: str | dict[str, Any],
    mmc_info: dict[str, dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Keep physical disks from lsblk JSON; skip loops, zram, eMMC boot/rpmb, and empty readers."""
    if isinstance(payload, str):
        data = json.loads(payload)
    else:
        data = payload
    devices = data.get("blockdevices", []) if isinstance(data, dict) else []
    extra = mmc_info or {}
    disks: list[dict[str, str]] = []
    for device in devices:
        if not isinstance(device, dict):
            continue
        name = clean_text(device.get("name"))
        kind = clean_text(device.get("type")).casefold()
        size = device.get("size") or 0
        try:
            size_bytes = int(size)
        except (TypeError, ValueError):
            size_bytes = 0
        if kind != "disk":
            continue
        if skip_block_device(name):
            continue
        if size_bytes <= 0:
            continue
        vendor = clean_text(device.get("vendor")).rstrip("-_.").strip()
        model = clean_text(device.get("model"))
        serial = useful_serial(device.get("serial"))
        mmc = extra.get(name) or {}
        if name.startswith("mmcblk"):
            serial = serial or useful_serial(mmc.get("serial"))
            model = model or clean_text(mmc.get("name")) or name
            vendor = vendor or mmc_manfid_make(mmc.get("manfid"))
        tran = connection_label(device.get("tran"), name)
        details_parts = [format_capacity(size_bytes)]
        if tran:
            details_parts.append(tran)
        details = " · ".join(part for part in details_parts if part)
        make = infer_drive_make(vendor, model)
        make, model, details = tidy_drive_identity(make or vendor, model or name, details, tran, name)
        disks.append(
            {
                "name": name,
                "make": make,
                "model": model or name,
                "serial": serial,
                "details": details,
                "tran": tran,
            }
        )
    return disks


def skip_network_iface(name: str) -> bool:
    lowered = name.casefold()
    if lowered == "lo":
        return True
    return any(lowered.startswith(prefix) for prefix in SKIP_NET_PREFIXES if prefix != "lo")


def _hostname() -> str:
    return socket.gethostname() or "this-machine"


def _read_dmi(name: str) -> tuple[str, bool]:
    path = Path("/sys/class/dmi/id") / name
    try:
        text = path.read_text(encoding="utf-8", errors="replace").replace("\x00", "").strip()
        return text, False
    except PermissionError:
        return "", True
    except OSError:
        return "", False


def _admin_serial_locked(result: subprocess.CompletedProcess[str]) -> bool:
    text = f"{result.stdout or ''}\n{result.stderr or ''}".casefold()
    return "account is locked" in text or "account locked" in text or "faillock" in text


def _run_admin_serial_command(command: list[str]) -> tuple[subprocess.CompletedProcess[str] | None, str]:
    try:
        return run_args(command, timeout=180), ""
    except FileNotFoundError:
        return None, PKEXEC_MISSING_MESSAGE
    except subprocess.TimeoutExpired:
        return None, PKEXEC_TIMEOUT_MESSAGE


def _serial_from_admin_result(result: subprocess.CompletedProcess[str]) -> tuple[str, bool]:
    if result.returncode == 126:
        _set_admin_serial_error(PKEXEC_DISMISSED_MESSAGE)
        return "", True
    if _admin_serial_locked(result):
        _set_admin_serial_error(ACCOUNT_LOCKED_MESSAGE)
        return "", True
    if result.returncode != 0:
        _set_admin_serial_error(PKEXEC_FAILED_MESSAGE)
        return "", True
    return useful_serial(result.stdout), False


def _try_admin_serial() -> tuple[str, bool]:
    """Return (serial, cancelled). Prefer pkexec of a root-owned system binary."""
    clear_admin_serial_error()
    commands = admin_serial_commands()
    if commands:
        last_empty = False
        for command in commands:
            result, error = _run_admin_serial_command(command)
            if error:
                _set_admin_serial_error(error)
                return "", True
            if result is None:
                _set_admin_serial_error(PKEXEC_FAILED_MESSAGE)
                return "", True
            serial, cancelled = _serial_from_admin_result(result)
            if cancelled:
                return "", True
            if serial:
                return serial, False
            last_empty = True
            if result.returncode != 0:
                break
        if last_empty:
            _set_admin_serial_error(SERIAL_EMPTY_AFTER_ADMIN_MESSAGE)
            return "", False
    helper = serial_helper_path()
    if helper is None:
        _set_admin_serial_error(HELPER_MISSING_MESSAGE)
        return "", True
    copy_path: Path | None = None
    copy_dir: Path | None = None
    result: subprocess.CompletedProcess[str] | None = None
    try:
        try:
            copy_path = copy_serial_helper_for_admin(helper)
            copy_dir = copy_path.parent
        except OSError:
            _set_admin_serial_error(HELPER_COPY_FAILED_MESSAGE)
            return "", True
        command = admin_serial_command(copy_path)
        if command is None:
            _set_admin_serial_error(HELPER_MISSING_MESSAGE)
            return "", True
        result, error = _run_admin_serial_command(command)
        if error:
            _set_admin_serial_error(error)
            return "", True
    finally:
        if copy_path is not None:
            try:
                copy_path.unlink(missing_ok=True)
            except OSError:
                pass
        if copy_dir is not None:
            try:
                copy_dir.rmdir()
            except OSError:
                pass
    if result is None:
        _set_admin_serial_error(PKEXEC_FAILED_MESSAGE)
        return "", True
    serial, cancelled = _serial_from_admin_result(result)
    if cancelled:
        return "", True
    if not serial:
        _set_admin_serial_error(SERIAL_EMPTY_AFTER_ADMIN_MESSAGE)
        return "", False
    return serial, False


def collect_system_serial(ask_admin: bool) -> tuple[str, str]:
    """Return (serial, details_hint). Never stores placeholder serial text."""
    denied = False
    for field in ("product_serial", "board_serial"):
        text, permission_denied = _read_dmi(field)
        if permission_denied:
            denied = True
            continue
        serial = useful_serial(text)
        if serial:
            return serial, ""
    pi_serial = useful_serial(read_text("/sys/firmware/devicetree/base/serial-number"))
    if pi_serial:
        return pi_serial, ""
    if denied and ask_admin:
        serial, cancelled = _try_admin_serial()
        if serial:
            return serial, ""
        return "", NEEDS_ADMIN_HINT
    if denied:
        return "", NEEDS_ADMIN_HINT
    try:
        result = run_args(["dmidecode", "-s", "system-serial-number"], timeout=10)
        serial = useful_serial(result.stdout)
        if serial:
            return serial, ""
    except (FileNotFoundError, subprocess.TimeoutExpired, PermissionError):
        pass
    return "", ""


def scan_system(hostname: str, ask_admin: bool) -> dict[str, Any]:
    make = clean_text(read_text("/sys/class/dmi/id/sys_vendor"))
    model = clean_text(read_text("/sys/class/dmi/id/product_name"))
    cpu = parse_cpu_model(read_text("/proc/cpuinfo"))
    ram = format_ram_gb(parse_mem_total_kb(read_text("/proc/meminfo")))
    serial, _hint = collect_system_serial(ask_admin=ask_admin)
    details = " · ".join(part for part in (cpu, ram, hostname) if part)
    return blank_item(
        machine=hostname,
        category="PC / Laptop",
        make=make,
        model=model or hostname,
        serial=serial,
        details=details,
        last_seen=utc_now(),
        last_scanned=uk_today(),
        placement="primary",
        source=SOURCE_LOCAL,
    )


def scan_monitors(hostname: str, drm_root: Path | None = None) -> list[dict[str, Any]]:
    root = drm_root or Path("/sys/class/drm")
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    if not root.is_dir():
        return items
    for connector in sorted(root.iterdir()):
        edid_path = connector / "edid"
        if not edid_path.is_file():
            continue
        try:
            blob = edid_path.read_bytes()
        except OSError:
            continue
        parsed = parse_edid(blob)
        if not parsed:
            continue
        key = (parsed["make"], parsed["model"], parsed["serial"])
        if key in seen:
            continue
        seen.add(key)
        connector_label = connector.name.split("-", 1)[-1] if "-" in connector.name else connector.name
        items.append(
            blank_item(
                machine=hostname,
                category="Monitor",
                make=parsed["make"],
                model=parsed["model"] or connector.name,
                serial=parsed["serial"],
                details=connector_label,
                last_seen=utc_now(),
                last_scanned=uk_today(),
                source=SOURCE_LOCAL,
            )
        )
    return items


def scan_drives(
    hostname: str,
    lsblk_json: str | None = None,
    mmc_info: dict[str, dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    if lsblk_json is None:
        try:
            result = run_args(
                ["lsblk", "-J", "-b", "-o", "NAME,TYPE,VENDOR,MODEL,SERIAL,SIZE,TRAN"],
                timeout=20,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return []
        if result.returncode != 0 or not result.stdout.strip():
            return []
        lsblk_json = result.stdout
        if mmc_info is None:
            mmc_info = collect_mmc_info()
    items: list[dict[str, Any]] = []
    for disk in parse_lsblk_disks(lsblk_json, mmc_info=mmc_info):
        items.append(
            blank_item(
                machine=hostname,
                category="Drive",
                make=disk["make"],
                model=disk["model"],
                serial=disk["serial"],
                details=disk["details"],
                last_seen=utc_now(),
                last_scanned=uk_today(),
                tran=disk["tran"],
                source=SOURCE_LOCAL,
            )
        )
    return items


def permanent_mac(iface_name: str) -> str:
    try:
        result = run_args(["ethtool", "-P", iface_name], timeout=5)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    if result.returncode != 0:
        return ""
    text = clean_text(result.stdout)
    if not text:
        return ""
    return useful_mac(text.split()[-1])


def read_iface_mac(iface: Path) -> str:
    permanent = permanent_mac(iface.name)
    if permanent:
        return permanent
    sys_perm = useful_mac(read_text(iface / "perm_address"))
    if sys_perm:
        return sys_perm
    return useful_mac(read_text(iface / "address"))


def scan_network(hostname: str, net_root: Path | None = None) -> list[dict[str, Any]]:
    root = net_root or Path("/sys/class/net")
    items: list[dict[str, Any]] = []
    if not root.is_dir():
        return items
    for iface in sorted(root.iterdir()):
        name = iface.name
        if skip_network_iface(name):
            continue
        mac = read_iface_mac(iface)
        wifi = (iface / "wireless").is_dir() or (iface / "phy80211").exists()
        kind = "Wi-Fi" if wifi else "Ethernet"
        items.append(
            blank_item(
                machine=hostname,
                category="Network",
                make=kind,
                model=name,
                serial=mac,
                details=f"{kind} MAC",
                last_seen=utc_now(),
                last_scanned=uk_today(),
                placement="internal",
                source=SOURCE_LOCAL,
            )
        )
    return items


def _usb_interface_classes(device: Path) -> set[str]:
    classes: set[str] = set()
    parent = device.parent
    prefix = device.name + ":"
    try:
        children = list(parent.iterdir())
    except OSError:
        return classes
    for child in children:
        if child.name.startswith(prefix):
            classes.add(read_text(child / "bInterfaceClass").casefold())
    device_class = read_text(device / "bDeviceClass").casefold()
    if device_class:
        classes.add(device_class)
    return classes


def scan_usb(
    hostname: str,
    drive_serials: set[str],
    usb_root: Path | None = None,
    skip_usb_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    root = usb_root or Path("/sys/bus/usb/devices")
    items: list[dict[str, Any]] = []
    if not root.is_dir():
        return items
    drive_serials_folded = {serial.casefold() for serial in drive_serials if serial}
    skipped_ids = {clean_text(value).casefold() for value in (skip_usb_ids or set()) if value}
    for device in sorted(root.iterdir()):
        if not (device / "idVendor").is_file():
            continue
        vendor_id = read_text(device / "idVendor").casefold()
        product_id = read_text(device / "idProduct").casefold()
        usb_id = f"{vendor_id}:{product_id}" if vendor_id and product_id else ""
        if vendor_id == "1d6b":
            continue
        if usb_id and usb_id in skipped_ids:
            continue
        serial = useful_usb_serial(read_text(device / "serial"))
        if not serial:
            continue
        classes = _usb_interface_classes(device)
        if "08" in classes:
            continue
        if serial.casefold() in drive_serials_folded:
            continue
        manufacturer = clean_usb_manufacturer(read_text(device / "manufacturer"))
        product = read_text(device / "product")
        internal = is_internal_usb_part(manufacturer, product)
        items.append(
            blank_item(
                machine=hostname,
                category="USB Device",
                make=manufacturer,
                model=product or device.name,
                serial=serial,
                details=f"USB {read_text(device / 'idVendor')}:{read_text(device / 'idProduct')}",
                last_seen=utc_now(),
                last_scanned=uk_today(),
                placement="internal" if internal else "primary",
                source=SOURCE_LOCAL,
            )
        )
    return items


def strip_ansi(text: object) -> str:
    return ANSI_RE.sub("", "" if text is None else str(text))


def bluetooth_type_from_icon(icon: object) -> str:
    text = clean_text(icon).casefold()
    if not text:
        return ""
    mapped = BLUETOOTH_ICON_TYPES.get(text)
    if mapped:
        return mapped
    token = text.split("-")[-1].strip()
    if not token:
        return ""
    return token[:1].upper() + token[1:]


def parse_bluetoothctl_devices(output: object) -> list[dict[str, str]]:
    devices: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in strip_ansi(output).splitlines():
        line = raw.strip()
        if not line.casefold().startswith("device "):
            continue
        parts = line.split(None, 2)
        if len(parts) < 2:
            continue
        mac = useful_bluetooth_mac(parts[1])
        if not mac or mac in seen:
            continue
        seen.add(mac)
        name = clean_text(parts[2]) if len(parts) > 2 else ""
        devices.append({"mac": mac, "name": name, "icon": ""})
    return devices


def parse_bluetoothctl_info(output: object) -> dict[str, str]:
    mac = ""
    name = ""
    alias = ""
    icon = ""
    paired = ""
    for raw in strip_ansi(output).splitlines():
        line = raw.strip()
        lowered = line.casefold()
        if lowered.startswith("device ") and not mac:
            bits = line.split()
            if len(bits) >= 2:
                mac = useful_bluetooth_mac(bits[1])
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        folded = key.strip().casefold()
        text = clean_text(value)
        if folded == "name":
            name = text
        elif folded == "alias":
            alias = text
        elif folded == "icon":
            icon = text
        elif folded == "paired":
            paired = text
    return {"mac": mac, "name": name or alias, "icon": icon, "paired": paired}


def _bluetoothctl_text(result: subprocess.CompletedProcess[str] | None) -> str:
    if result is None:
        return ""
    return f"{result.stdout or ''}\n{result.stderr or ''}"


def bluetoothctl_unavailable(result: subprocess.CompletedProcess[str] | None) -> bool:
    if result is None:
        return True
    blob = strip_ansi(_bluetoothctl_text(result)).casefold()
    return any(marker in blob for marker in BLUETOOTH_MISSING_MARKERS)


def bluetoothctl_unknown_command(result: subprocess.CompletedProcess[str] | None) -> bool:
    blob = strip_ansi(_bluetoothctl_text(result)).casefold()
    return "invalid command" in blob or "unknown command" in blob


def run_bluetoothctl(
    args: list[str],
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> subprocess.CompletedProcess[str] | None:
    run = runner or run_args
    try:
        return run(["bluetoothctl", *args], timeout=8)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError, PermissionError):
        return None


def collect_paired_bluetooth_devices(
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> list[dict[str, str]]:
    listed: subprocess.CompletedProcess[str] | None = None
    for command in (["devices", "Paired"], ["paired-devices"]):
        result = run_bluetoothctl(command, runner=runner)
        if bluetoothctl_unavailable(result):
            return []
        if bluetoothctl_unknown_command(result) or result is None or result.returncode != 0:
            continue
        listed = result
        break
    if listed is None or listed.returncode != 0:
        return []
    devices = parse_bluetoothctl_devices(listed.stdout)
    collected: list[dict[str, str]] = []
    seen: set[str] = set()
    for device in devices:
        mac = device["mac"]
        if mac in seen:
            continue
        info_result = run_bluetoothctl(["info", mac], runner=runner)
        info = parse_bluetoothctl_info(info_result.stdout if info_result is not None else "")
        paired = clean_text(info.get("paired")).casefold()
        if paired and paired not in {"yes", "true", "1"}:
            continue
        seen.add(mac)
        collected.append(
            {
                "mac": mac,
                "name": info.get("name") or device.get("name") or mac,
                "icon": info.get("icon") or "",
            }
        )
    return collected


def scan_bluetooth(
    hostname: str,
    devices: list[dict[str, str]] | None = None,
    source: str = SOURCE_LOCAL,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> list[dict[str, Any]]:
    rows = devices if devices is not None else collect_paired_bluetooth_devices(runner=runner)
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for device in rows:
        if not isinstance(device, dict):
            continue
        mac = useful_bluetooth_mac(device.get("mac"))
        if not mac or mac in seen:
            continue
        seen.add(mac)
        name = clean_text(device.get("name")) or mac
        kind = clean_text(device.get("type")) or bluetooth_type_from_icon(device.get("icon"))
        items.append(
            blank_item(
                machine=hostname,
                category="Bluetooth Device",
                make=kind,
                model=name,
                serial="",
                details=mac,
                last_seen=utc_now(),
                last_scanned=uk_today(),
                placement="primary",
                source=source,
            )
        )
    return items


def usb_id_from_item(item: dict[str, Any]) -> str:
    return usb_id_from_details(item.get("details"))


def parse_input_devices(text: object) -> list[dict[str, str]]:
    devices: list[dict[str, str]] = []
    current: dict[str, str] = {}

    def store() -> None:
        if current.get("name"):
            devices.append(dict(current))

    for raw in str(text or "").splitlines():
        line = raw.rstrip()
        if not line:
            store()
            current = {}
            continue
        if line.startswith("I:"):
            current = {}
            for part in line[2:].split():
                if "=" not in part:
                    continue
                key, value = part.split("=", 1)
                current[key.strip().casefold()] = value.strip().casefold()
            continue
        if line.startswith("N: Name="):
            current["name"] = line.split("=", 1)[1].strip().strip('"')
        elif line.startswith("P: Phys="):
            current["phys"] = line.split("=", 1)[1].strip()
        elif line.startswith("S: Sysfs="):
            current["sysfs"] = line.split("=", 1)[1].strip()
        elif line.startswith("U: Uniq="):
            current["uniq"] = line.split("=", 1)[1].strip()
        elif line.startswith("H: Handlers="):
            current["handlers"] = line.split("=", 1)[1].strip()
    store()
    return devices


def parse_lsusb(text: object) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for raw in str(text or "").splitlines():
        match = LSUSB_RE.search(raw.strip())
        if not match:
            continue
        usb_id = f"{match.group(1).casefold()}:{match.group(2).casefold()}"
        rest = clean_text(match.group(3))
        found[usb_id] = {"make": "", "model": rest}
    return found


def input_usb_id(device: dict[str, str]) -> str:
    vendor = clean_text(device.get("vendor")).casefold()
    product = clean_text(device.get("product")).casefold()
    if len(vendor) != 4 or len(product) != 4:
        return ""
    if vendor == "0000" and product == "0000":
        return ""
    return f"{vendor}:{product}"


def input_usb_port(device: dict[str, str]) -> str:
    sysfs = clean_text(device.get("sysfs"))
    match = USB_SYSFS_RE.search(sysfs)
    if match:
        port = match.group(1)
        if ":" not in port:
            return port
        return port.split(":", 1)[0]
    phys = clean_text(device.get("phys"))
    if "/input" in phys:
        return phys.split("/input", 1)[0]
    return phys


def is_builtin_input_device(device: dict[str, str]) -> bool:
    bus = clean_text(device.get("bus")).casefold()
    name = clean_text(device.get("name")).casefold()
    if bus in BUILTIN_INPUT_BUSES:
        return True
    return any(marker in name for marker in BUILTIN_INPUT_MARKERS)


def input_base_name(name: object) -> str:
    text = clean_text(name)
    folded = text.casefold()
    for suffix in INPUT_SUBDEVICE_SUFFIXES:
        if folded.endswith(suffix):
            return text[: -len(suffix)].strip()
    return text


def group_looks_like_keyboard_mouse(devices: list[dict[str, str]]) -> bool:
    names = " ".join(clean_text(device.get("name")) for device in devices).casefold()
    handlers = " ".join(clean_text(device.get("handlers")) for device in devices).casefold()
    if any(marker in names for marker in BUILTIN_INPUT_MARKERS):
        return False
    if any(word in names for word in ("monitor", "audio", "camera", "webcam")):
        return False
    if any(word in names for word in KEYBOARD_MOUSE_WORDS):
        return True
    if "mouse" in handlers.split() or any(token.startswith("mouse") for token in handlers.split()):
        return True
    return False


def group_is_wireless_combo(devices: list[dict[str, str]]) -> bool:
    names = " ".join(clean_text(device.get("name")) for device in devices).casefold()
    handlers = " ".join(clean_text(device.get("handlers")) for device in devices).casefold()
    if "2.4g" not in names and "2.4ghz" not in names:
        return False
    keyboard = "keyboard" in names or "kbd" in handlers.split()
    mouse = "mouse" in names or any(token.startswith("mouse") for token in handlers.split())
    combo_name = "keyboard & mouse" in names or "keyboard and mouse" in names
    return combo_name or (keyboard and mouse)


def is_logitech_receiver(usb_id: str, name: object = "") -> bool:
    vendor, _, product = clean_text(usb_id).casefold().partition(":")
    blob = clean_text(name).casefold()
    if vendor != LOGITECH_VENDOR:
        return False
    if product in LOGITECH_RECEIVER_IDS:
        return True
    return any(marker in blob for marker in ("receiver", "unifying", "bolt"))


def read_usb_sysfs_identity(port: str, usb_root: Path | None = None) -> dict[str, str]:
    root = usb_root or Path("/sys/bus/usb/devices")
    device = root / port
    if not port or not device.is_dir():
        return {"make": "", "model": "", "serial": ""}
    return {
        "make": clean_usb_manufacturer(read_text(device / "manufacturer")),
        "model": clean_text(read_text(device / "product")),
        "serial": useful_usb_serial(read_text(device / "serial")),
    }


def collect_hidpp_devices(power_root: Path | None = None) -> list[dict[str, str]]:
    root = power_root or Path("/sys/class/power_supply")
    found: list[dict[str, str]] = []
    if not root.is_dir():
        return found
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return found
    seen: set[str] = set()
    for entry in entries:
        if not entry.name.startswith("hidpp_battery_"):
            continue
        serial = useful_serial(read_text(entry / "serial_number"))
        model = clean_text(read_text(entry / "model_name"))
        make = clean_text(read_text(entry / "manufacturer")) or "Logitech"
        key = serial.casefold() or f"{make.casefold()}|{model.casefold()}|{entry.name}"
        if key in seen:
            continue
        seen.add(key)
        if not model and not serial:
            continue
        found.append(
            {
                "make": make,
                "model": model or "Logitech device",
                "serial": serial,
                "name": entry.name,
            }
        )
    return found


def collect_lsusb_text(
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> str:
    run = runner or run_args
    try:
        result = run(["lsusb"], timeout=8)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError, PermissionError):
        return ""
    if result is None or result.returncode != 0:
        return ""
    return result.stdout or ""


def keyboard_mouse_details(usb_id: str) -> str:
    return f"USB {usb_id}" if usb_id else ""


def build_keyboard_mouse_records(
    input_text: object,
    lsusb_text: object = "",
    hidpp_devices: list[dict[str, str]] | None = None,
    usb_root: Path | None = None,
    usb_serials: dict[str, str] | None = None,
    use_usb_sysfs: bool = True,
) -> list[dict[str, str]]:
    parsed = parse_input_devices(input_text)
    lsusb = parse_lsusb(lsusb_text)
    groups: dict[tuple[str, str, str], list[dict[str, str]]] = {}
    for device in parsed:
        if is_builtin_input_device(device):
            continue
        if clean_text(device.get("bus")).casefold() != USB_INPUT_BUS:
            continue
        usb_id = input_usb_id(device)
        port = input_usb_port(device) or usb_id
        groups.setdefault((usb_id, port, clean_text(device.get("bus"))), []).append(device)

    records: list[dict[str, str]] = []
    logitech_receivers: list[dict[str, str]] = []
    for (usb_id, port, _bus), devices in groups.items():
        if not group_looks_like_keyboard_mouse(devices):
            continue
        names = [input_base_name(device.get("name")) for device in devices]
        base_name = next((name for name in names if name), "")
        usb_info = lsusb.get(usb_id) or {}
        sysfs_info = read_usb_sysfs_identity(port, usb_root=usb_root) if use_usb_sysfs else {"make": "", "model": "", "serial": ""}
        make = sysfs_info.get("make") or clean_usb_manufacturer(usb_info.get("make")) or ""
        model = sysfs_info.get("model") or usb_info.get("model") or base_name
        serial = (
            sysfs_info.get("serial")
            or useful_usb_serial((usb_serials or {}).get(usb_id))
            or useful_usb_serial(devices[0].get("uniq"))
        )
        if group_is_wireless_combo(devices):
            model = WIRELESS_COMBO_MODEL
        record = {
            "usb_id": usb_id,
            "make": make,
            "model": model or base_name or usb_id,
            "serial": serial,
            "port": port,
        }
        if is_logitech_receiver(usb_id, f"{make} {model} {base_name}"):
            logitech_receivers.append(record)
            continue
        records.append(record)

    batteries = hidpp_devices if hidpp_devices is not None else collect_hidpp_devices()
    if batteries and (logitech_receivers or any(is_logitech_receiver(usb_id) for usb_id in lsusb)):
        receiver_id = ""
        if logitech_receivers:
            receiver_id = logitech_receivers[0]["usb_id"]
        else:
            receiver_id = next((usb_id for usb_id in lsusb if is_logitech_receiver(usb_id, lsusb[usb_id].get("model"))), "")
        for battery in batteries:
            model_name = clean_text(battery.get("model"))
            serial_number = useful_serial(battery.get("serial"))
            if not model_name and not serial_number:
                continue
            records.append(
                {
                    "usb_id": receiver_id,
                    "make": battery.get("make") or "Logitech",
                    "model": model_name or "Logitech device",
                    "serial": serial_number,
                    "port": "",
                }
            )
    else:
        records.extend(logitech_receivers)
    return records


def scan_keyboards_mice(
    hostname: str,
    input_text: str | None = None,
    lsusb_text: str | None = None,
    hidpp_devices: list[dict[str, str]] | None = None,
    usb_root: Path | None = None,
    usb_serials: dict[str, str] | None = None,
    use_usb_sysfs: bool = True,
    source: str = SOURCE_LOCAL,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> list[dict[str, Any]]:
    if input_text is None:
        input_text = read_text("/proc/bus/input/devices")
    if lsusb_text is None:
        lsusb_text = collect_lsusb_text(runner=runner)
    records = build_keyboard_mouse_records(
        input_text or "",
        lsusb_text or "",
        hidpp_devices=hidpp_devices,
        usb_root=usb_root,
        usb_serials=usb_serials,
        use_usb_sysfs=use_usb_sysfs,
    )
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for record in records:
        usb_id = clean_text(record.get("usb_id")).casefold()
        serial = useful_usb_serial(record.get("serial"))
        model = clean_text(record.get("model"))
        key = (usb_id, serial.casefold(), model.casefold() if not serial else "")
        if key in seen:
            continue
        seen.add(key)
        items.append(
            blank_item(
                machine=hostname,
                category="Keyboard / Mouse",
                make=record.get("make") or "",
                model=model or usb_id or "Keyboard / Mouse",
                serial=serial,
                details=keyboard_mouse_details(usb_id),
                last_seen=utc_now(),
                last_scanned=uk_today(),
                placement="primary",
                source=source,
            )
        )
    return items


def scan_machine(ask_admin: bool = True, hostname: str | None = None) -> list[dict[str, Any]]:
    if not ask_admin:
        clear_admin_serial_error()
    host = hostname or _hostname()
    items: list[dict[str, Any]] = [scan_system(host, ask_admin=ask_admin)]
    items.extend(scan_monitors(host))
    drives = scan_drives(host)
    items.extend(drives)
    items.extend(scan_network(host))
    drive_serials = {clean_text(item.get("serial")) for item in drives}
    keyboards = scan_keyboards_mice(host)
    skip_usb_ids = {
        usb_id_from_item(item)
        for item in keyboards
        if usb_id_from_item(item)
    }
    items.extend(scan_usb(host, drive_serials, skip_usb_ids=skip_usb_ids))
    items.extend(keyboards)
    items.extend(scan_bluetooth(host))
    return relink_parents(items)


def scan_machine_safe(
    ask_admin: bool = True,
    hostname: str | None = None,
    on_error: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    try:
        return scan_machine(ask_admin=ask_admin, hostname=hostname)
    except Exception as exc:  # pragma: no cover - last-resort GUI guard
        if on_error:
            on_error(str(exc))
        return []
