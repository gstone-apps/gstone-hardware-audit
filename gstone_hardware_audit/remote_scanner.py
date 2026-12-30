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

"""Read-only SSH scan of another Linux machine."""

from __future__ import annotations

import base64
import json
import re
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from gstone_hardware_audit.inventory import (
    SOURCE_REMOTE,
    blank_item,
    clean_text,
    is_internal_usb_part,
    relink_parents,
    uk_today,
    useful_mac,
    utc_now,
)
from gstone_hardware_audit.scanner import (
    clean_usb_manufacturer,
    format_ram_gb,
    host_process_env,
    parse_cpu_model,
    parse_edid,
    parse_lsblk_disks,
    parse_mem_total_kb,
    scan_bluetooth,
    scan_keyboards_mice,
    skip_network_iface,
    usb_id_from_item,
    useful_serial,
    useful_usb_serial,
)

SSH_TIMEOUT = 25
HOST_PROBE_TIMEOUT = 0.4
HOST_PROBE_WORKERS = 16
NOT_RESPONDING_SUFFIX = " (not responding)"
HOST_POINTS_TO = " → "
REMOTE_SERIAL_PROMPT = "This computer needs its password to read the serial number. Enter it now?"
TARGET_RE = re.compile(r"^(?:[A-Za-z0-9._-]+@)?[A-Za-z0-9._-]+$")
FORBIDDEN_TARGET_CHARS = set(" \t\r\n;|&$`()<>\"'\\")

REMOTE_COLLECTOR = r'''
import base64, json, socket, subprocess, sys
from pathlib import Path

TRY_SUDO = __TRY_SUDO__
SUDO_PASSWORD = __SUDO_PASSWORD__
SUDO_AUTH_FAILED = False
SUDO_AUTH_MARKERS = ("incorrect password", "sorry, try again", "authentication failure")

def read_bytes(path):
    try:
        return Path(path).read_bytes()
    except OSError:
        return b""

def read_text(path):
    data = read_bytes(path)
    return data.replace(b"\x00", b"").decode("utf-8", "replace").strip()

def run(args, input_text=None, timeout=15):
    try:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            shell=False,
            check=False,
            timeout=timeout,
            input=input_text,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None

def useful(text):
    value = (text or "").strip()
    lowered = value.casefold()
    if not value or lowered in {
        "none", "0", "default string", "to be filled by o.e.m.",
        "to be filled by oem", "system serial number", "not specified",
    }:
        return ""
    compact = lowered.replace(":", "").replace("-", "").replace(" ", "")
    if compact and set(compact) <= {"0"}:
        return ""
    return value

def sudo_auth_failed(result):
    blob = ((result.stderr or "") + "\n" + (result.stdout or "")).casefold()
    return any(marker in blob for marker in SUDO_AUTH_MARKERS)

def read_serial():
    global SUDO_AUTH_FAILED
    for path in (
        "/sys/class/dmi/id/product_serial",
        "/sys/class/dmi/id/board_serial",
        "/sys/firmware/devicetree/base/serial-number",
    ):
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except PermissionError:
            text = ""
        except OSError:
            text = ""
        serial = useful(text)
        if serial:
            return serial
    if not TRY_SUDO:
        return ""
    commands = (
        ["sudo", "-n", "cat", "/sys/class/dmi/id/product_serial"],
        ["sudo", "-n", "cat", "/sys/class/dmi/id/board_serial"],
        ["sudo", "-n", "dmidecode", "-s", "system-serial-number"],
    )
    if SUDO_PASSWORD:
        commands = (
            ["sudo", "-S", "-p", "", "cat", "/sys/class/dmi/id/product_serial"],
            ["sudo", "-S", "-p", "", "cat", "/sys/class/dmi/id/board_serial"],
            ["sudo", "-S", "-p", "", "dmidecode", "-s", "system-serial-number"],
        )
    stdin = (SUDO_PASSWORD + "\n") if SUDO_PASSWORD else None
    for args in commands:
        result = run(args, input_text=stdin, timeout=12)
        if result is None:
            continue
        if SUDO_PASSWORD and sudo_auth_failed(result):
            SUDO_AUTH_FAILED = True
            return ""
        serial = useful(result.stdout)
        if serial:
            return serial
    return ""

def cpu_model():
    text = read_text("/proc/cpuinfo")
    for line in text.splitlines():
        lower = line.lower()
        if lower.startswith("model name") or lower.startswith("cpu model") or lower.startswith("hardware"):
            return line.split(":", 1)[-1].strip()
    return ""

def ram_kb():
    for line in read_text("/proc/meminfo").splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1])
    return 0

monitors = []
drm = Path("/sys/class/drm")
if drm.is_dir():
    for connector in sorted(drm.iterdir()):
        edid_path = connector / "edid"
        blob = read_bytes(edid_path)
        if not blob:
            continue
        label = connector.name.split("-", 1)[-1] if "-" in connector.name else connector.name
        monitors.append({"connector": label, "edid_b64": base64.b64encode(blob).decode("ascii")})

lsblk = {}
result = run(["lsblk", "-J", "-b", "-o", "NAME,TYPE,VENDOR,MODEL,SERIAL,SIZE,TRAN"], timeout=15)
if result is not None and result.returncode == 0 and result.stdout.strip():
    try:
        lsblk = json.loads(result.stdout)
    except json.JSONDecodeError:
        lsblk = {}

def iface_mac(iface):
    result = run(["ethtool", "-P", iface.name], timeout=5)
    if result is not None and result.returncode == 0 and result.stdout.strip():
        candidate = result.stdout.strip().split()[-1]
        if candidate:
            return candidate.upper()
    perm = read_text(iface / "perm_address").upper()
    if perm:
        return perm
    return read_text(iface / "address").upper()

network = []
net = Path("/sys/class/net")
if net.is_dir():
    for iface in sorted(net.iterdir()):
        mac = iface_mac(iface)
        wifi = (iface / "wireless").is_dir() or (iface / "phy80211").exists()
        network.append({"name": iface.name, "mac": mac, "wifi": bool(wifi)})

mmc = {}
block = Path("/sys/block")
if block.is_dir():
    for entry in sorted(block.iterdir()):
        name = entry.name
        lowered = name.casefold()
        if not lowered.startswith("mmcblk"):
            continue
        if "boot" in lowered or "rpmb" in lowered:
            continue
        mmc[name] = {
            "serial": read_text(entry / "device" / "serial"),
            "name": read_text(entry / "device" / "name"),
            "manfid": read_text(entry / "device" / "manfid"),
        }

usb = []
usb_root = Path("/sys/bus/usb/devices")
if usb_root.is_dir():
    for device in sorted(usb_root.iterdir()):
        if not (device / "idVendor").is_file():
            continue
        classes = []
        prefix = device.name + ":"
        try:
            children = list(usb_root.iterdir())
        except OSError:
            children = []
        for child in children:
            if child.name.startswith(prefix):
                classes.append(read_text(child / "bInterfaceClass"))
        device_class = read_text(device / "bDeviceClass")
        if device_class:
            classes.append(device_class)
        usb.append({
            "manufacturer": read_text(device / "manufacturer"),
            "product": read_text(device / "product"),
            "serial": read_text(device / "serial"),
            "idVendor": read_text(device / "idVendor"),
            "idProduct": read_text(device / "idProduct"),
            "classes": classes,
            "name": device.name,
        })

def strip_ansi(text):
    value = text or ""
    out = []
    i = 0
    while i < len(value):
        if value[i] == "\x1b" and i + 1 < len(value) and value[i + 1] == "[":
            i += 2
            while i < len(value) and not value[i].isalpha():
                i += 1
            i += 1
            continue
        out.append(value[i])
        i += 1
    return "".join(out)

def bluetooth_text(result):
    if result is None:
        return ""
    return strip_ansi((result.stdout or "") + "\n" + (result.stderr or ""))

def bluetooth_missing(result):
    blob = bluetooth_text(result).casefold()
    return any(marker in blob for marker in (
        "failed to connect",
        "no default controller",
        "no controllers available",
        "org.bluez.error",
    ))

def bluetooth_unknown(result):
    blob = bluetooth_text(result).casefold()
    return "invalid command" in blob or "unknown command" in blob

def parse_bt_mac(value):
    text = (value or "").strip().upper().replace("-", ":")
    parts = text.split(":")
    if len(parts) != 6:
        return ""
    try:
        nums = [int(part, 16) for part in parts]
    except ValueError:
        return ""
    if any(num < 0 or num > 255 for num in nums):
        return ""
    if all(num == 0 for num in nums) or all(num == 255 for num in nums):
        return ""
    return ":".join(f"{num:02X}" for num in nums)

bluetooth = []
listed = None
for command in (["bluetoothctl", "devices", "Paired"], ["bluetoothctl", "paired-devices"]):
    result = run(command, timeout=8)
    if result is None or bluetooth_missing(result):
        listed = None
        break
    if bluetooth_unknown(result) or result.returncode != 0:
        continue
    listed = result
    break
if listed is not None and listed.returncode == 0:
    seen_bt = set()
    for raw in strip_ansi(listed.stdout).splitlines():
        line = raw.strip()
        if not line.lower().startswith("device "):
            continue
        bits = line.split(None, 2)
        if len(bits) < 2:
            continue
        mac = parse_bt_mac(bits[1])
        if not mac or mac in seen_bt:
            continue
        name = bits[2].strip() if len(bits) > 2 else ""
        icon = ""
        info = run(["bluetoothctl", "info", mac], timeout=8)
        if info is not None:
            paired = ""
            for info_line in strip_ansi(info.stdout).splitlines():
                text = info_line.strip()
                lower = text.lower()
                if lower.startswith("name:"):
                    name = text.split(":", 1)[1].strip() or name
                elif lower.startswith("alias:") and not name:
                    name = text.split(":", 1)[1].strip()
                elif lower.startswith("icon:"):
                    icon = text.split(":", 1)[1].strip()
                elif lower.startswith("paired:"):
                    paired = text.split(":", 1)[1].strip().lower()
            if paired and paired not in {"yes", "true", "1"}:
                continue
        seen_bt.add(mac)
        bluetooth.append({"mac": mac, "name": name or mac, "icon": icon})

lsusb_text = ""
lsusb_result = run(["lsusb"], timeout=8)
if lsusb_result is not None and lsusb_result.returncode == 0:
    lsusb_text = lsusb_result.stdout or ""

hidpp = []
power = Path("/sys/class/power_supply")
if power.is_dir():
    try:
        batteries = sorted(power.iterdir())
    except OSError:
        batteries = []
    for entry in batteries:
        if not entry.name.startswith("hidpp_battery_"):
            continue
        hidpp.append({
            "name": entry.name,
            "manufacturer": read_text(entry / "manufacturer"),
            "model_name": read_text(entry / "model_name"),
            "serial_number": read_text(entry / "serial_number"),
        })

payload = {
    "hostname": socket.gethostname() or "remote-machine",
    "system": {
        "make": read_text("/sys/class/dmi/id/sys_vendor"),
        "model": read_text("/sys/class/dmi/id/product_name"),
        "cpu": cpu_model(),
        "ram_kb": ram_kb(),
        "serial": read_serial(),
        "sudo_auth_failed": SUDO_AUTH_FAILED,
    },
    "chassis_type": read_text("/sys/class/dmi/id/chassis_type"),
    "monitors": monitors,
    "drives": lsblk,
    "mmc": mmc,
    "network": network,
    "usb": usb,
    "bluetooth": bluetooth,
    "input_devices": read_text("/proc/bus/input/devices"),
    "lsusb": lsusb_text,
    "hidpp": hidpp,
}
json.dump(payload, sys.stdout, ensure_ascii=False)
'''


class RemoteScanError(Exception):
    """Plain-English remote scan failure."""


def ssh_config_path() -> Path:
    return Path.home() / ".ssh" / "config"


def parse_ssh_config_hosts(text: str) -> list[str]:
    hosts: list[str] = []
    seen: set[str] = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "#" in line:
            line = line.split("#", 1)[0].strip()
        parts = line.split()
        if not parts or parts[0].casefold() != "host":
            continue
        for alias in parts[1:]:
            if any(token in alias for token in ("*", "?", "!")):
                continue
            if alias not in seen:
                seen.add(alias)
                hosts.append(alias)
    hosts.sort(key=str.casefold)
    return hosts


def parse_ssh_config_endpoints(text: str) -> dict[str, dict[str, str]]:
    """Map each Host alias to HostName and Port without changing ssh config."""
    endpoints: dict[str, dict[str, str]] = {}
    aliases: list[str] = []
    hostname = ""
    port = "22"
    in_host = False

    def store() -> None:
        for alias in aliases:
            endpoints[alias] = {"hostname": hostname or alias, "port": port or "22"}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "#" in line:
            line = line.split("#", 1)[0].strip()
        parts = line.split()
        if not parts:
            continue
        key = parts[0].casefold()
        if key == "host":
            if in_host:
                store()
            aliases = [alias for alias in parts[1:] if not any(token in alias for token in ("*", "?", "!"))]
            hostname = ""
            port = "22"
            in_host = True
            continue
        if not in_host or len(parts) < 2:
            continue
        if key == "hostname":
            hostname = parts[1]
        elif key == "port" and parts[1].isdigit():
            port = parts[1]
    if in_host:
        store()
    return endpoints


def load_ssh_config_endpoints(path: Path | None = None) -> dict[str, dict[str, str]]:
    config = path or ssh_config_path()
    try:
        text = config.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    return parse_ssh_config_endpoints(text)


def remote_host_label(
    name: object,
    points_to: object = "",
    *,
    online: bool = True,
    probed: bool = False,
) -> str:
    alias = clean_text(name)
    target = clean_text(points_to)
    label = alias
    if target and target.casefold() != alias.casefold():
        label = f"{alias}{HOST_POINTS_TO}{target}"
    if probed and not online:
        label = f"{label}{NOT_RESPONDING_SUFFIX}"
    return label


def host_alias_from_label(label: object) -> str:
    text = clean_text(label)
    if text.endswith(NOT_RESPONDING_SUFFIX):
        text = text[: -len(NOT_RESPONDING_SUFFIX)].strip()
    if HOST_POINTS_TO in text:
        text = text.split(HOST_POINTS_TO, 1)[0].strip()
    return text


def probe_tcp_port(host: str, port: int = 22, timeout: float = HOST_PROBE_TIMEOUT) -> bool:
    target = clean_text(host)
    if not target:
        return False
    try:
        with socket.create_connection((target, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def probe_ssh_config_hosts(
    aliases: list[str],
    endpoints: dict[str, dict[str, str]] | None = None,
    *,
    timeout: float = HOST_PROBE_TIMEOUT,
) -> dict[str, bool]:
    mapping = endpoints if endpoints is not None else load_ssh_config_endpoints()
    results = {alias: False for alias in aliases}
    if not aliases:
        return results

    def check(alias: str) -> tuple[str, bool]:
        info = mapping.get(alias) or {}
        hostname = clean_text(info.get("hostname")) or alias
        port_text = clean_text(info.get("port")) or "22"
        try:
            port = int(port_text)
        except ValueError:
            port = 22
        return alias, probe_tcp_port(hostname, port, timeout=timeout)

    workers = min(HOST_PROBE_WORKERS, max(1, len(aliases)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(check, alias) for alias in aliases]
        for future in as_completed(futures):
            try:
                alias, ok = future.result()
            except Exception:
                continue
            results[alias] = ok
    return results


def ordered_remote_hosts(aliases: list[str], reachable: dict[str, bool] | None = None) -> list[tuple[str, bool]]:
    status = reachable or {}
    up = [alias for alias in aliases if status.get(alias, True)]
    down = [alias for alias in aliases if not status.get(alias, True)]
    return [(alias, True) for alias in up] + [(alias, False) for alias in down]


def load_ssh_config_hosts(path: Path | None = None) -> list[str]:
    config = path or ssh_config_path()
    try:
        text = config.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return parse_ssh_config_hosts(text)


def validate_ssh_target(target: object) -> str:
    text = "" if target is None else str(target)
    if not text or text != text.strip():
        raise RemoteScanError(
            "Please enter a valid host name or user@host without spaces or special characters."
        )
    if text.startswith("-"):
        raise RemoteScanError(
            "Please enter a valid host name or user@host without spaces or special characters."
        )
    if any(char in FORBIDDEN_TARGET_CHARS for char in text):
        raise RemoteScanError(
            "Please enter a valid host name or user@host without spaces or special characters."
        )
    if not TARGET_RE.match(text):
        raise RemoteScanError(
            "Please enter a valid host name or user@host without spaces or special characters."
        )
    return text


def ssh_command(target: str) -> list[str]:
    safe = validate_ssh_target(target)
    return [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "--",
        safe,
        "python3",
        "-",
    ]


def build_remote_payload(try_sudo: bool, sudo_password: str = "") -> str:
    script = REMOTE_COLLECTOR.replace("__TRY_SUDO__", "True" if try_sudo else "False")
    return script.replace("__SUDO_PASSWORD__", json.dumps(sudo_password or ""))


def friendly_ssh_error(
    target: str,
    *,
    returncode: int | None = None,
    stderr: str = "",
    timed_out: bool = False,
    missing_ssh: bool = False,
) -> str:
    host = target or "the remote PC"
    err = (stderr or "").casefold()
    if missing_ssh:
        return "SSH is not installed on this computer, so a remote scan cannot run."
    if timed_out or "timed out" in err or "connection timed out" in err or "no route to host" in err:
        return f"Could not reach {host} — check it is powered on and on your network or Tailscale."
    if "could not resolve" in err or "name or service not known" in err or "nodename nor servname" in err:
        return f"Could not reach {host} — check it is powered on and on your network or Tailscale."
    if "connection refused" in err:
        return f"Could not reach {host} — check it is powered on and on your network or Tailscale."
    if "remote host identification has changed" in err or "host key verification failed" in err:
        return (
            f"The identity of {host} has changed since the last SSH connection. "
            "This can mean the machine was reinstalled, or that something is intercepting the connection. "
            "Check that machine, then remove the old key from the known hosts list only if you trust it."
        )
    if "permission denied" in err or "publickey" in err or "authentication failed" in err:
        return f"SSH login to {host} was refused — make sure key-based SSH access is set up for this machine."
    if (
        "python3: command not found" in err
        or "python3: not found" in err
        or ("no such file or directory" in err and "python3" in err)
    ):
        return f"Python 3 was not found on {host}. Install python3 on that machine and try again."
    if returncode not in (None, 0) and "python3" in err:
        return f"Python 3 was not found on {host}. Install python3 on that machine and try again."
    return f"Could not scan {host}. Check SSH access and try again."


def items_from_remote_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    hostname = clean_text(payload.get("hostname")) or "remote-machine"
    system = payload.get("system") if isinstance(payload.get("system"), dict) else {}
    make = clean_text(system.get("make"))
    model = clean_text(system.get("model")) or hostname
    cpu = clean_text(system.get("cpu")) or parse_cpu_model("")
    ram_kb = system.get("ram_kb") or 0
    try:
        ram_kb_int = int(ram_kb)
    except (TypeError, ValueError):
        ram_kb_int = parse_mem_total_kb("")
    ram = format_ram_gb(ram_kb_int) if ram_kb_int else ""
    serial = useful_serial(system.get("serial"))
    details = " · ".join(part for part in (cpu, ram, hostname) if part)
    items: list[dict[str, Any]] = [
        blank_item(
            machine=hostname,
            category="PC / Laptop",
            make=make,
            model=model,
            serial=serial,
            details=details,
            last_seen=utc_now(),
            last_scanned=uk_today(),
            placement="primary",
            source=SOURCE_REMOTE,
        )
    ]

    seen_monitors: set[tuple[str, str, str]] = set()
    for monitor in payload.get("monitors") or []:
        if not isinstance(monitor, dict):
            continue
        try:
            blob = base64.b64decode(monitor.get("edid_b64") or "", validate=False)
        except (ValueError, TypeError):
            continue
        parsed = parse_edid(blob)
        if not parsed:
            continue
        key = (parsed["make"], parsed["model"], parsed["serial"])
        if key in seen_monitors:
            continue
        seen_monitors.add(key)
        connector = clean_text(monitor.get("connector"))
        items.append(
            blank_item(
                machine=hostname,
                category="Monitor",
                make=parsed["make"],
                model=parsed["model"] or connector,
                serial=parsed["serial"],
                details=connector,
                last_seen=utc_now(),
                last_scanned=uk_today(),
                source=SOURCE_REMOTE,
            )
        )

    drives_payload = payload.get("drives") or {}
    mmc_payload = payload.get("mmc") if isinstance(payload.get("mmc"), dict) else {}
    drive_items: list[dict[str, Any]] = []
    if isinstance(drives_payload, dict):
        for disk in parse_lsblk_disks(drives_payload, mmc_info=mmc_payload):
            drive_items.append(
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
                    source=SOURCE_REMOTE,
                )
            )
    items.extend(drive_items)
    drive_serials = {clean_text(item.get("serial")).casefold() for item in drive_items if item.get("serial")}

    for iface in payload.get("network") or []:
        if not isinstance(iface, dict):
            continue
        name = clean_text(iface.get("name"))
        if not name or skip_network_iface(name):
            continue
        mac = useful_mac(iface.get("mac"))
        kind = "Wi-Fi" if iface.get("wifi") else "Ethernet"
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
                source=SOURCE_REMOTE,
            )
        )

    hidpp_rows = []
    for battery in payload.get("hidpp") or []:
        if not isinstance(battery, dict):
            continue
        hidpp_rows.append(
            {
                "make": clean_text(battery.get("manufacturer")) or "Logitech",
                "model": clean_text(battery.get("model_name")),
                "serial": clean_text(battery.get("serial_number")),
                "name": clean_text(battery.get("name")),
            }
        )
    usb_serials: dict[str, str] = {}
    for device in payload.get("usb") or []:
        if not isinstance(device, dict):
            continue
        vendor_id = clean_text(device.get("idVendor")).casefold()
        product_id = clean_text(device.get("idProduct")).casefold()
        if vendor_id and product_id:
            usb_serials[f"{vendor_id}:{product_id}"] = clean_text(device.get("serial"))
    keyboard_items = scan_keyboards_mice(
        hostname,
        input_text=str(payload.get("input_devices") or ""),
        lsusb_text=str(payload.get("lsusb") or ""),
        hidpp_devices=hidpp_rows,
        usb_serials=usb_serials,
        use_usb_sysfs=False,
        source=SOURCE_REMOTE,
    )
    skip_usb_ids = {usb_id_from_item(item) for item in keyboard_items if usb_id_from_item(item)}

    for device in payload.get("usb") or []:
        if not isinstance(device, dict):
            continue
        vendor_id = clean_text(device.get("idVendor")).casefold()
        product_id = clean_text(device.get("idProduct")).casefold()
        usb_id = f"{vendor_id}:{product_id}" if vendor_id and product_id else ""
        if vendor_id == "1d6b":
            continue
        if usb_id and usb_id in skip_usb_ids:
            continue
        serial = useful_usb_serial(device.get("serial"))
        if not serial:
            continue
        classes = {clean_text(value).casefold() for value in (device.get("classes") or [])}
        if "08" in classes:
            continue
        if serial.casefold() in drive_serials:
            continue
        manufacturer = clean_usb_manufacturer(device.get("manufacturer"))
        product = clean_text(device.get("product"))
        internal = is_internal_usb_part(manufacturer, product)
        items.append(
            blank_item(
                machine=hostname,
                category="USB Device",
                make=manufacturer,
                model=product or clean_text(device.get("name")),
                serial=serial,
                details=f"USB {clean_text(device.get('idVendor'))}:{clean_text(device.get('idProduct'))}",
                last_seen=utc_now(),
                last_scanned=uk_today(),
                placement="internal" if internal else "primary",
                source=SOURCE_REMOTE,
            )
        )
    items.extend(keyboard_items)
    bluetooth_rows = payload.get("bluetooth") if isinstance(payload.get("bluetooth"), list) else []
    items.extend(scan_bluetooth(hostname, bluetooth_rows, source=SOURCE_REMOTE))
    return relink_parents(items)


def scan_remote(target: str, try_sudo: bool = True, sudo_password: str = "") -> list[dict[str, Any]]:
    host = validate_ssh_target(target)
    command = ssh_command(host)
    payload = build_remote_payload(try_sudo=try_sudo, sudo_password=sudo_password)
    try:
        result = subprocess.run(
            command,
            input=payload,
            capture_output=True,
            text=True,
            shell=False,
            check=False,
            timeout=SSH_TIMEOUT,
            env=host_process_env(),
        )
    except FileNotFoundError as exc:
        raise RemoteScanError(friendly_ssh_error(host, missing_ssh=True)) from exc
    except subprocess.TimeoutExpired as exc:
        raise RemoteScanError(friendly_ssh_error(host, timed_out=True)) from exc
    if result.returncode != 0:
        raise RemoteScanError(
            friendly_ssh_error(host, returncode=result.returncode, stderr=result.stderr or "")
        )
    stdout = (result.stdout or "").strip()
    if not stdout:
        raise RemoteScanError(friendly_ssh_error(host, returncode=result.returncode, stderr=result.stderr or ""))
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        err = (result.stderr or "").casefold()
        if "python3" in err:
            raise RemoteScanError(friendly_ssh_error(host, returncode=127, stderr=result.stderr or "")) from exc
        raise RemoteScanError(f"Could not scan {host}. The remote machine did not return a hardware list.") from exc
    if not isinstance(data, dict):
        raise RemoteScanError(f"Could not scan {host}. The remote machine did not return a hardware list.")
    system = data.get("system") if isinstance(data.get("system"), dict) else {}
    if data.get("sudo_auth_failed") or system.get("sudo_auth_failed"):
        raise RemoteScanError(f"Wrong password for {host}.")
    return items_from_remote_payload(data)
