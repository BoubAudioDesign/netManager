from __future__ import annotations

import re
from typing import Any, Callable, Iterable, TypeVar

T = TypeVar("T")

AP_BOARD_PREFIXES = ("cap", "wap", "rbcap", "rbwap", "audience", "rbd")
SWITCH_BOARD_PREFIXES = ("crs", "css")


def safe(fn: Callable[[], T], default: T) -> T:
    """Lecture optionnelle : un menu absent (paquet non installé...) ne doit pas tout casser."""
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return default


def ros_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "yes")


def to_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    m = re.match(r"\s*(-?\d+)", str(value))
    return int(m.group(1)) if m else None


def split_list(value: Any) -> list[str]:
    if value is None or value == "" or value is False:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value]
    return [p.strip() for p in str(value).split(",") if p.strip() and p.strip() != "none"]


def natural_key(name: str) -> list[Any]:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name or "")]


def join_list(items: Iterable[str]) -> str:
    return ",".join(sorted(set(items), key=natural_key))


def parse_vids(value: Any) -> list[int]:
    out: list[int] = []
    for part in split_list(value):
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        elif part.isdigit():
            out.append(int(part))
    return sorted(set(out))


def format_vids(vids: Iterable[int]) -> str:
    return ",".join(str(v) for v in sorted(set(vids)))


def parse_rate(rate: Any) -> int | None:
    m = re.match(r"\s*([\d.]+)\s*([KMG])bps", str(rate or ""))
    if not m:
        return None
    factor = {"K": 0.001, "M": 1, "G": 1000}[m.group(2)]
    return int(float(m.group(1)) * factor)


def parse_uptime(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value)
    total = 0
    units = {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}
    for num, unit in re.findall(r"(\d+)([wdhms])", text):
        total += int(num) * units[unit]
    hms = re.search(r"(\d+):(\d+):(\d+)$", text)
    if hms:
        total += int(hms.group(1)) * 3600 + int(hms.group(2)) * 60 + int(hms.group(3))
    return total


def parse_power(value: Any) -> float | None:
    if value is None or value == "":
        return None
    m = re.match(r"\s*([\d.]+)", str(value))
    return float(m.group(1)) if m else None


def iface_type(name: str, ros_type: str | None) -> str:
    n = (name or "").lower()
    if ros_type in (None, "", "ether"):
        if n.startswith(("sfp-sfpplus", "sfpplus", "sfp28", "qsfp")):
            return "sfp-plus"
        if n.startswith("sfp"):
            return "sfp"
        if n.startswith("combo"):
            return "combo"
        return "ether"
    if ros_type in ("wlan", "wifi", "cap"):
        return "wlan"
    return str(ros_type)


def looks_ap(board: str | None) -> bool:
    return (board or "").lower().replace(" ", "").startswith(AP_BOARD_PREFIXES)


def looks_infra(board: str | None, platform: str | None) -> bool:
    """Voisin de type routeur/switch (et non borne ou poste client)."""
    b = (board or "").lower()
    p = (platform or "").lower()
    if looks_ap(board):
        return False
    if "mikrotik" in p and b:
        return True
    return any(k in (b + " " + p) for k in ("procurve", "comware", "switch", "3com", "h3c", "crs", "css"))


def is_crs1xx(board: str | None) -> bool:
    b = (board or "").upper()
    return b.startswith("CRS1") or b.startswith("CRS2")


def guess_role(board: str | None) -> str:
    b = (board or "").lower()
    if looks_ap(board):
        return "ap"
    if b.startswith(SWITCH_BOARD_PREFIXES):
        return "switch"
    return "router"


def ros_quote(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$")
