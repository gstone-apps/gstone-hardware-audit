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

"""Find devices on the local home network, without logging in."""

from __future__ import annotations

import ipaddress
import shutil
import socket
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from gstone_hardware_audit.inventory import clean_text, useful_mac
from gstone_hardware_audit.remote_scanner import ssh_config_path
from gstone_hardware_audit.scanner import host_process_env, run_args
from gstone_hardware_audit.storage import (
    atomic_write_json,
    ignored_devices_path,
    last_discovery_path,
    load_json,
)

ProgressFn = Callable[[int, str], None]

DEFAULT_PREFIX = 24
MAX_DISCOVERY_HOSTS = 4096
PROBE_PORT = 22
PROBE_TIMEOUT = 0.35
PROBE_WORKERS = 32
NAME_TIMEOUT = 0.4
PROGRESS_MESSAGE = "Looking around your network… this takes about 20 seconds."

PRIVATE_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)

OUI_PATH = Path(__file__).with_name("oui_prefixes.txt")
_OUI_CACHE: dict[str, str] | None = None


@dataclass
class LocalSubnet:
    interface: str
    address: str
    network: ipaddress.IPv4Network

    @property
    def needs_confirm(self) -> bool:
        return self.network.prefixlen < DEFAULT_PREFIX

    @property
    def host_count(self) -> int:
        return max(self.network.num_addresses - 2, 0)


@dataclass
class DiscoveredDevice:
    name: str
    ip: str
    mac: str = ""
    maker: str = ""
    type_guess: str = "Device"
    ssh_open: bool = False
    already_in_inventory: bool = False
    online: bool = True
    hostname: str = ""
    lan_ip: str = ""
    os_name: str = ""
    ignore_key: str = ""
    inventory_machine: str = ""

    @classmethod
    def from_dict(cls, row: dict[str, Any] | None) -> DiscoveredDevice:
        data = row if isinstance(row, dict) else {}
        return cls(
            name=clean_text(data.get("name")),
            ip=clean_text(data.get("ip")),
            mac=clean_text(data.get("mac")),
            maker=clean_text(data.get("maker")),
            type_guess=clean_text(data.get("type_guess")) or "Device",
            ssh_open=bool(data.get("ssh_open")),
            already_in_inventory=bool(data.get("already_in_inventory")),
            online=bool(data.get("online", True)),
            hostname=clean_text(data.get("hostname")),
            lan_ip=clean_text(data.get("lan_ip")),
            os_name=clean_text(data.get("os_name")),
            ignore_key=clean_text(data.get("ignore_key")),
            inventory_machine=clean_text(data.get("inventory_machine")),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ip": self.ip,
            "mac": self.mac,
            "maker": self.maker,
            "type_guess": self.type_guess,
            "ssh_open": self.ssh_open,
            "already_in_inventory": self.already_in_inventory,
            "online": self.online,
            "hostname": self.hostname,
            "lan_ip": self.lan_ip,
            "os_name": self.os_name,
            "ignore_key": self.ignore_key,
            "inventory_machine": self.inventory_machine,
        }


@dataclass
class DiscoveryResult:
    devices: list[DiscoveredDevice] = field(default_factory=list)
    subnets: list[LocalSubnet] = field(default_factory=list)
    needs_large_confirm: bool = False
    large_subnets: list[LocalSubnet] = field(default_factory=list)
    message: str = ""


def is_private_ipv4(value: object) -> bool:
    try:
        address = ipaddress.ip_address(clean_text(value))
    except ValueError:
        return False
    if not isinstance(address, ipaddress.IPv4Address):
        return False
    return any(address in network for network in PRIVATE_NETWORKS)


def is_public_ipv4(value: object) -> bool:
    try:
        address = ipaddress.ip_address(clean_text(value))
    except ValueError:
        return False
    if not isinstance(address, ipaddress.IPv4Address):
        return False
    return not (address.is_private or address.is_loopback or address.is_link_local or address.is_multicast)


def parse_ip_addr_output(text: str) -> list[LocalSubnet]:
    found: list[LocalSubnet] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        parts = raw.split()
        if "inet" not in parts:
            continue
        try:
            inet_at = parts.index("inet")
            cidr = parts[inet_at + 1]
        except (ValueError, IndexError):
            continue
        iface = parts[1].rstrip(":") if len(parts) > 1 else ""
        if iface in {"lo", "tailscale0"} or iface.startswith("tailscale"):
            continue
        try:
            interface = ipaddress.ip_interface(cidr)
        except ValueError:
            continue
        if not isinstance(interface.ip, ipaddress.IPv4Address):
            continue
        if not is_private_ipv4(str(interface.ip)):
            continue
        network = interface.network
        key = f"{iface}:{network}"
        if key in seen:
            continue
        seen.add(key)
        found.append(LocalSubnet(interface=iface, address=str(interface.ip), network=network))
    return found


def local_private_subnets(addr_text: str | None = None) -> list[LocalSubnet]:
    if addr_text is None:
        try:
            result = run_args(["ip", "-4", "-o", "addr", "show"], timeout=5)
            addr_text = result.stdout if result.returncode == 0 else ""
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            addr_text = ""
        if not addr_text:
            addr_text = _fallback_addr_text()
    return parse_ip_addr_output(addr_text)


def _fallback_addr_text() -> str:
    lines: list[str] = []
    net_root = Path("/sys/class/net")
    if not net_root.is_dir():
        return ""
    for iface in sorted(net_root.iterdir()):
        name = iface.name
        if name == "lo" or name.startswith("tailscale"):
            continue
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                import fcntl
                import struct

                packed = fcntl.ioctl(
                    sock.fileno(),
                    0x8915,  # SIOCGIFADDR
                    struct.pack("256s", name.encode("utf-8")[:15]),
                )
                address = socket.inet_ntoa(packed[20:24])
            finally:
                sock.close()
        except OSError:
            continue
        if is_private_ipv4(address):
            lines.append(f"0: {name}    inet {address}/24")
    return "\n".join(lines)


def scan_network_for(subnet: LocalSubnet, allow_large: bool = False) -> ipaddress.IPv4Network:
    if subnet.network.prefixlen >= DEFAULT_PREFIX or allow_large:
        return subnet.network
    host = ipaddress.ip_interface(f"{subnet.address}/{DEFAULT_PREFIX}")
    return host.network


def parse_ip_neigh(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for raw in text.splitlines():
        parts = raw.split()
        if len(parts) < 5 or "lladdr" not in parts:
            continue
        ip = parts[0]
        if not is_private_ipv4(ip):
            continue
        mac = useful_mac(parts[parts.index("lladdr") + 1])
        if not mac:
            mac = _display_mac(parts[parts.index("lladdr") + 1])
        if mac:
            found[ip] = mac
    return found


def parse_proc_arp(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for raw in text.splitlines()[1:]:
        parts = raw.split()
        if len(parts) < 4:
            continue
        ip, _hw, flags, mac = parts[0], parts[1], parts[2], parts[3]
        if flags == "0x0":
            continue
        if not is_private_ipv4(ip):
            continue
        cleaned = useful_mac(mac) or _display_mac(mac)
        if cleaned:
            found[ip] = cleaned
    return found


def _display_mac(value: object) -> str:
    text = clean_text(value).upper().replace("-", ":")
    parts = text.split(":")
    if len(parts) != 6:
        return ""
    try:
        numbers = [int(part, 16) for part in parts]
    except ValueError:
        return ""
    if all(part == 0 for part in numbers) or all(part == 255 for part in numbers):
        return ""
    if numbers[0] & 1:
        return ""
    return ":".join(f"{part:02X}" for part in numbers)


def read_neighbours(
    neigh_text: str | None = None,
    arp_text: str | None = None,
) -> dict[str, str]:
    found: dict[str, str] = {}
    if arp_text is None:
        try:
            arp_text = Path("/proc/net/arp").read_text(encoding="utf-8", errors="replace")
        except OSError:
            arp_text = ""
    found.update(parse_proc_arp(arp_text or ""))
    if neigh_text is None:
        try:
            result = run_args(["ip", "neigh"], timeout=5)
            neigh_text = result.stdout if result.returncode == 0 else ""
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            neigh_text = ""
    found.update(parse_ip_neigh(neigh_text or ""))
    return found


def probe_ssh_port(ip: str, timeout: float = PROBE_TIMEOUT) -> bool:
    if not is_private_ipv4(ip):
        return False
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((ip, PROBE_PORT))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def probe_hosts(
    hosts: Iterable[str],
    *,
    timeout: float = PROBE_TIMEOUT,
    workers: int = PROBE_WORKERS,
    progress: ProgressFn | None = None,
) -> dict[str, bool]:
    targets = [ip for ip in hosts if is_private_ipv4(ip)]
    results: dict[str, bool] = {ip: False for ip in targets}
    if not targets:
        return results
    done = 0
    total = len(targets)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(probe_ssh_port, ip, timeout): ip for ip in targets}
        for future in as_completed(futures):
            ip = futures[future]
            try:
                results[ip] = bool(future.result())
            except Exception:
                results[ip] = False
            done += 1
            if progress is not None:
                percent = 20 + int(60 * done / total)
                progress(percent, PROGRESS_MESSAGE)
    return results


def hosts_in_network(network: ipaddress.IPv4Network, skip: Iterable[str] = ()) -> list[str]:
    skipped = {clean_text(ip) for ip in skip}
    hosts: list[str] = []
    for host in network.hosts():
        text = str(host)
        if text in skipped:
            continue
        if not is_private_ipv4(text):
            continue
        hosts.append(text)
        if len(hosts) >= MAX_DISCOVERY_HOSTS:
            break
    return hosts


def load_oui_table(path: Path | None = None) -> dict[str, str]:
    global _OUI_CACHE
    target = path or OUI_PATH
    if path is None and _OUI_CACHE is not None:
        return _OUI_CACHE
    table: dict[str, str] = {}
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "\t" not in line:
            continue
        prefix, maker = line.split("\t", 1)
        key = prefix.strip().upper().replace(":", "").replace("-", "")
        if len(key) >= 6 and maker.strip():
            table[key[:6]] = maker.strip()
    if path is None:
        _OUI_CACHE = table
    return table


def mac_vendor(mac: object, table: dict[str, str] | None = None) -> str:
    text = _display_mac(mac) or useful_mac(mac)
    if not text:
        return ""
    first = int(text.split(":")[0], 16)
    if first & 2:
        return ""
    prefix = text.replace(":", "")[:6]
    lookup = table if table is not None else load_oui_table()
    return lookup.get(prefix, "")


def reverse_dns_name(ip: str, timeout: float = NAME_TIMEOUT) -> str:
    if not is_private_ipv4(ip):
        return ""
    found: list[str] = []

    def lookup() -> None:
        try:
            name, _aliases, _addrs = socket.gethostbyaddr(ip)
        except OSError:
            return
        found.append(name)

    worker = threading.Thread(target=lookup, daemon=True)
    worker.start()
    worker.join(timeout)
    if not found:
        return ""
    host = clean_text(found[0]).rstrip(".")
    if not host or host == ip or host.casefold() in {"_gateway", "gateway"}:
        return ""
    return host.split(".")[0] if host.endswith(".local") else host


def mdns_name(ip: str) -> str:
    if not is_private_ipv4(ip):
        return ""
    if shutil.which("avahi-resolve") is None:
        return ""
    try:
        result = subprocess.run(
            ["avahi-resolve", "-a", ip],
            capture_output=True,
            text=True,
            shell=False,
            check=False,
            timeout=1.5,
            env=host_process_env(),
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return ""
    if result.returncode != 0:
        return ""
    parts = (result.stdout or "").split()
    if len(parts) < 2:
        return ""
    host = clean_text(parts[-1]).rstrip(".")
    if not host or host == ip:
        return ""
    return host.split(".")[0]


def resolve_name(ip: str) -> str:
    return mdns_name(ip) or reverse_dns_name(ip)


def resolve_names(ips: Iterable[str], workers: int = 16) -> dict[str, str]:
    targets = [ip for ip in ips if is_private_ipv4(ip)]
    found: dict[str, str] = {ip: "" for ip in targets}
    if not targets:
        return found
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(resolve_name, ip): ip for ip in targets}
        for future in as_completed(futures):
            ip = futures[future]
            try:
                found[ip] = future.result() or ""
            except Exception:
                found[ip] = ""
    return found


def inventory_macs(items: Iterable[dict[str, Any]]) -> dict[str, str]:
    found: dict[str, str] = {}
    for item in items:
        mac = useful_mac(item.get("serial"))
        if mac:
            found[mac] = clean_text(item.get("machine"))
        details = clean_text(item.get("details"))
        for token in details.replace(",", " ").split():
            extra = useful_mac(token)
            if extra:
                found[extra] = clean_text(item.get("machine"))
    return found


def inventory_names(items: Iterable[dict[str, Any]]) -> set[str]:
    names: set[str] = set()
    for item in items:
        machine = clean_text(item.get("machine"))
        if machine and machine.casefold() != "manual":
            names.add(machine.casefold())
        model = clean_text(item.get("model"))
        if item.get("category") == "PC / Laptop" and model:
            names.add(model.casefold())
    return names


def match_inventory(
    device: DiscoveredDevice,
    items: Iterable[dict[str, Any]],
) -> tuple[bool, str]:
    macs = inventory_macs(items)
    names = inventory_names(items)
    if device.mac and device.mac in macs:
        return True, macs[device.mac]
    candidates = [
        device.hostname,
        device.name,
        device.inventory_machine,
    ]
    for candidate in candidates:
        key = clean_text(candidate).casefold()
        if key and key in names:
            return True, clean_text(candidate)
        short = key.split(".")[0]
        if short and short in names:
            return True, clean_text(candidate)
    return False, ""


def ignore_key_for(mac: str = "", ip: str = "", name: str = "") -> str:
    cleaned = useful_mac(mac) or _display_mac(mac)
    if cleaned:
        return f"mac:{cleaned}"
    if clean_text(name):
        return f"name:{clean_text(name).casefold()}"
    if clean_text(ip):
        return f"ip:{clean_text(ip)}"
    return ""


def load_ignored_keys(path: Path | None = None) -> set[str]:
    payload = load_json(path or ignored_devices_path(), {"ignored": []})
    rows = payload.get("ignored", []) if isinstance(payload, dict) else payload
    keys: set[str] = set()
    if not isinstance(rows, list):
        return keys
    for row in rows:
        text = clean_text(row)
        if text:
            keys.add(text)
    return keys


def save_ignored_keys(keys: Iterable[str], path: Path | None = None) -> None:
    cleaned = sorted({clean_text(key) for key in keys if clean_text(key)})
    atomic_write_json(path or ignored_devices_path(), {"ignored": cleaned})


def clear_ignored_keys(path: Path | None = None) -> None:
    save_ignored_keys([], path=path)


def save_last_discovery(devices: Iterable[DiscoveredDevice], path: Path | None = None) -> None:
    rows = [device.as_dict() for device in devices]
    atomic_write_json(path or last_discovery_path(), {"devices": rows})


def load_last_discovery(path: Path | None = None) -> list[DiscoveredDevice]:
    payload = load_json(path or last_discovery_path(), {"devices": []})
    rows = payload.get("devices", []) if isinstance(payload, dict) else payload
    devices: list[DiscoveredDevice] = []
    if not isinstance(rows, list):
        return devices
    for row in rows:
        if not isinstance(row, dict):
            continue
        device = DiscoveredDevice.from_dict(row)
        if device.ip or device.name or device.hostname:
            devices.append(device)
    return devices


def discovered_scan_machines(
    devices: Iterable[DiscoveredDevice],
    *,
    ssh_aliases: Iterable[str] = (),
    ssh_endpoints: dict[str, dict[str, str]] | None = None,
    local_names: Iterable[str] = (),
    local_ips: Iterable[str] = (),
) -> list[tuple[str, str, str]]:
    """Return (name, points_to, scan_target) for Find Devices machines."""
    aliases = {clean_text(alias).casefold() for alias in ssh_aliases if clean_text(alias)}
    endpoints = ssh_endpoints or {}
    known_hosts = set(aliases)
    known_ips: set[str] = set()
    for alias, info in endpoints.items():
        known_hosts.add(clean_text(alias).casefold())
        hostname = clean_text((info or {}).get("hostname"))
        if hostname:
            known_hosts.add(hostname.casefold())
            if is_private_ipv4(hostname) or hostname.replace(".", "").isdigit():
                known_ips.add(hostname)
    skip_names = {clean_text(name).casefold() for name in local_names if clean_text(name)}
    skip_ips = {clean_text(ip) for ip in local_ips if clean_text(ip)}
    found: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for device in devices:
        if not (device.ssh_open or clean_text(device.type_guess).casefold() == "computer"):
            continue
        name = _pick_name(device.inventory_machine, device.hostname, device.name, fallback=device.ip)
        ip = clean_text(device.lan_ip) or clean_text(device.ip)
        if not name and not ip:
            continue
        keys = {clean_text(name).casefold(), clean_text(device.hostname).casefold(), clean_text(device.name).casefold()}
        keys.discard("")
        if keys & skip_names or ip in skip_ips:
            continue
        if keys & known_hosts or ip in known_ips:
            continue
        target = ssh_target_for_device(device, [
            {"alias": alias, "hostname": clean_text((endpoints.get(alias) or {}).get("hostname")), "user": ""}
            for alias in ssh_aliases
        ]) or ip or name
        marker = clean_text(target).casefold()
        if not marker or marker in seen or marker in known_hosts:
            continue
        seen.add(marker)
        found.append((name or ip, ip or name, target))
    found.sort(key=lambda row: (row[0].casefold(), row[1]))
    return found


def parse_ssh_config_entries(text: str) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    aliases: list[str] = []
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
            if current is not None:
                for alias in aliases:
                    row = dict(current)
                    row["alias"] = alias
                    entries.append(row)
            aliases = [alias for alias in parts[1:] if not any(token in alias for token in ("*", "?", "!"))]
            current = {"hostname": "", "user": ""}
            continue
        if current is None or len(parts) < 2:
            continue
        if key == "hostname":
            current["hostname"] = parts[1]
        elif key == "user":
            current["user"] = parts[1]
    if current is not None:
        for alias in aliases:
            row = dict(current)
            row["alias"] = alias
            entries.append(row)
    return entries


def load_ssh_config_entries(path: Path | None = None) -> list[dict[str, str]]:
    config = path or ssh_config_path()
    try:
        text = config.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return parse_ssh_config_entries(text)


def ssh_target_for_device(
    device: DiscoveredDevice,
    entries: list[dict[str, str]] | None = None,
) -> str:
    rows = entries if entries is not None else load_ssh_config_entries()
    aliases = {clean_text(row.get("alias")).casefold(): clean_text(row.get("alias")) for row in rows}
    names = [
        device.hostname,
        device.inventory_machine,
        device.name,
    ]
    for name in names:
        key = clean_text(name).casefold()
        if key in aliases:
            return aliases[key]
        short = key.split(".")[0]
        if short in aliases:
            return aliases[short]
    ips = {clean_text(device.ip), clean_text(device.lan_ip)}
    ips.discard("")
    for row in rows:
        hostname = clean_text(row.get("hostname"))
        alias = clean_text(row.get("alias"))
        if hostname in ips or alias in ips:
            return alias
        if hostname.casefold() in {clean_text(name).casefold() for name in names if name}:
            return alias
    return ""


def item_from_device(device: DiscoveredDevice) -> dict[str, Any]:
    from gstone_hardware_audit.inventory import SOURCE_NETWORK, blank_item, uk_today

    name = device.name or device.hostname or device.ip
    details_parts = []
    if device.mac:
        details_parts.append(f"MAC {device.mac}")
    if device.ip:
        details_parts.append(device.ip)
    return blank_item(
        machine="Manual",
        category="Household / Other",
        make=device.maker,
        model=name,
        serial="",
        details=" · ".join(details_parts),
        notes="",
        last_scanned=uk_today(),
        placement="primary",
        source=SOURCE_NETWORK,
    )


def _pick_name(*candidates: object, fallback: str = "") -> str:
    for candidate in candidates:
        text = clean_text(candidate)
        if text:
            return text
    return fallback


def _merge_device(existing: DiscoveredDevice, incoming: DiscoveredDevice) -> DiscoveredDevice:
    existing.mac = existing.mac or incoming.mac
    existing.maker = existing.maker or incoming.maker
    existing.hostname = existing.hostname or incoming.hostname
    existing.lan_ip = existing.lan_ip or incoming.lan_ip
    existing.os_name = existing.os_name or incoming.os_name
    existing.inventory_machine = existing.inventory_machine or incoming.inventory_machine
    existing.ssh_open = existing.ssh_open or incoming.ssh_open
    existing.already_in_inventory = existing.already_in_inventory or incoming.already_in_inventory
    existing.online = existing.online or incoming.online
    existing.ip = existing.lan_ip or existing.ip or incoming.ip
    existing.type_guess = "Computer" if existing.ssh_open else existing.type_guess
    existing.name = _pick_name(
        existing.inventory_machine,
        existing.hostname,
        incoming.name,
        existing.name,
        fallback=existing.ip,
    )
    existing.ignore_key = ignore_key_for(existing.mac, existing.ip, existing.name)
    return existing


def discover_devices(
    items: Iterable[dict[str, Any]] | None = None,
    *,
    ignored: Iterable[str] | None = None,
    allow_large: bool = False,
    probe: bool = True,
    progress: ProgressFn | None = None,
    addr_text: str | None = None,
    neigh_text: str | None = None,
    arp_text: str | None = None,
    probe_results: dict[str, bool] | None = None,
    names: dict[str, str] | None = None,
) -> DiscoveryResult:
    inventory = list(items or [])
    ignored_keys = set(ignored) if ignored is not None else load_ignored_keys()
    if progress:
        progress(2, PROGRESS_MESSAGE)
    subnets = local_private_subnets(addr_text)
    large = [subnet for subnet in subnets if subnet.needs_confirm]
    if large and not allow_large:
        return DiscoveryResult(
            devices=[],
            subnets=subnets,
            needs_large_confirm=True,
            large_subnets=large,
            message="This network is larger than a typical home network.",
        )

    neighbours = read_neighbours(neigh_text=neigh_text, arp_text=arp_text)
    if progress:
        progress(10, PROGRESS_MESSAGE)

    targets: list[str] = []
    local_ips = {subnet.address for subnet in subnets}
    for subnet in subnets:
        network = scan_network_for(subnet, allow_large=allow_large)
        targets.extend(hosts_in_network(network, skip=local_ips))
    # Keep unique order
    seen_targets: set[str] = set()
    unique_targets: list[str] = []
    for ip in targets:
        if ip not in seen_targets:
            seen_targets.add(ip)
            unique_targets.append(ip)

    ssh_map = dict(probe_results or {})
    if probe and probe_results is None:
        ssh_map = probe_hosts(unique_targets, progress=progress)
        neighbours.update(read_neighbours())
    elif progress:
        progress(80, PROGRESS_MESSAGE)

    devices_by_key: dict[str, DiscoveredDevice] = {}

    def remember(device: DiscoveredDevice) -> None:
        matched, machine = match_inventory(device, inventory)
        device.already_in_inventory = matched
        if machine:
            device.inventory_machine = machine
            if not device.hostname:
                device.hostname = machine
        device.name = _pick_name(
            device.inventory_machine,
            device.hostname,
            device.name,
            fallback=device.ip,
        )
        device.type_guess = "Computer" if device.ssh_open else "Device"
        device.maker = device.maker or mac_vendor(device.mac)
        device.ignore_key = ignore_key_for(device.mac, device.ip, device.name)
        if device.ignore_key and device.ignore_key in ignored_keys:
            return
        keys = []
        if device.mac:
            keys.append(f"mac:{device.mac}")
        if device.hostname:
            keys.append(f"name:{device.hostname.casefold()}")
        if device.inventory_machine:
            keys.append(f"name:{device.inventory_machine.casefold()}")
        if device.ip:
            keys.append(f"ip:{device.ip}")
        existing = None
        for key in keys:
            if key in devices_by_key:
                existing = devices_by_key[key]
                break
        if existing is None:
            stored = device
        else:
            stored = _merge_device(existing, device)
        for key in keys:
            devices_by_key[key] = stored
        if stored.mac:
            devices_by_key[f"mac:{stored.mac}"] = stored
        if stored.ip:
            devices_by_key[f"ip:{stored.ip}"] = stored

    lan_ips = set(neighbours) | {ip for ip, open_ssh in ssh_map.items() if open_ssh}
    for subnet in subnets:
        lan_ips.add(subnet.address)
        remember(
            DiscoveredDevice(
                name=socket.gethostname() or subnet.address,
                ip=subnet.address,
                mac=_local_mac(subnet.interface),
                hostname=socket.gethostname() or "",
                lan_ip=subnet.address,
                ssh_open=False,
                online=True,
            )
        )

    name_cache = dict(names or {})
    lookup_ips = [ip for ip in lan_ips if ip not in local_ips and is_private_ipv4(ip)]
    if names is None:
        name_cache.update(resolve_names(lookup_ips))
    for ip in sorted(lan_ips, key=lambda value: tuple(int(part) for part in value.split("."))):
        if ip in local_ips:
            continue
        if not is_private_ipv4(ip):
            continue
        mac = neighbours.get(ip, "")
        hostname = name_cache.get(ip) or ""
        remember(
            DiscoveredDevice(
                name=hostname or ip,
                ip=ip,
                mac=mac,
                maker=mac_vendor(mac),
                hostname=hostname,
                lan_ip=ip,
                ssh_open=bool(ssh_map.get(ip)),
                online=True,
            )
        )

    unique: list[DiscoveredDevice] = []
    seen_ids: set[int] = set()
    for device in devices_by_key.values():
        marker = id(device)
        if marker in seen_ids:
            continue
        seen_ids.add(marker)
        unique.append(device)

    unique.sort(
        key=lambda row: (
            not row.online,
            not row.already_in_inventory,
            not row.ssh_open,
            clean_text(row.name).casefold(),
            row.ip,
        )
    )
    if progress:
        progress(100, "Finished looking around your network.")
    return DiscoveryResult(
        devices=unique,
        subnets=subnets,
        needs_large_confirm=False,
        large_subnets=large,
        message=PROGRESS_MESSAGE,
    )


def _local_mac(interface: str) -> str:
    if not interface:
        return ""
    try:
        from gstone_hardware_audit.scanner import read_iface_mac

        return read_iface_mac(Path("/sys/class/net") / interface)
    except Exception:
        path = Path("/sys/class/net") / interface / "address"
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""
        return useful_mac(text)
