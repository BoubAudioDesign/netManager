"""Analyse à la demande d'un device client (tâche client_scan) : lecture seule, sans privilège.

Sondes : ping (TTL, latence), DNS inverse, ports TCP courants (connexion simple) avec bannières
(SSH, HTTP/HTTPS, FTP…), nom NetBIOS, nom mDNS, description UPnP, SNMP v2c « public »
(sysDescr, uptime), et nmap s'il est installé (1000 ports TCP, versions, scripts « safe » ; avec CAP_NET_RAW :
scan SYN, UDP ciblé, empreinte du système et uptime). Le système est estimé à partir de ces indices
et de la classe DHCP annoncée par le client (jamais certain).
"""
from __future__ import annotations

import ipaddress
import re
import shutil
import socket
import ssl
import struct
import subprocess
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Any

PORTS: dict[int, str] = {
    21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "dns", 80: "http", 110: "pop3", 135: "msrpc",
    139: "netbios-ssn", 143: "imap", 443: "https", 445: "smb", 515: "lpd", 548: "afp", 554: "rtsp",
    631: "ipp", 993: "imaps", 1883: "mqtt", 1900: "upnp", 2049: "nfs", 3000: "http-alt", 3306: "mysql",
    3389: "rdp", 5000: "upnp/airplay", 5001: "https-alt", 5357: "wsd", 5432: "postgresql", 5555: "adb",
    5900: "vnc", 7000: "airplay", 8000: "http-alt", 8008: "googlecast", 8009: "googlecast",
    8080: "http-proxy", 8443: "https-alt", 8888: "http-alt", 9000: "http-alt", 9100: "jetdirect",
    32400: "plex", 49152: "upnp", 62078: "iphone-sync",
}
HTTP_PORTS = {80, 3000, 5000, 8000, 8008, 8080, 8888, 9000, 49152}
HTTPS_PORTS = {443, 5001, 8443}
BANNER_PORTS = {21, 22, 23, 25, 110, 143}


# ------------------------------------------------------------------ sondes réseau


def ping(ip: str, count: int = 2) -> dict[str, Any]:
    try:
        out = subprocess.run(["ping", "-c", str(count), "-W", "1", "-n", ip], capture_output=True, text=True,
                             timeout=count + 3).stdout
    except (OSError, subprocess.SubprocessError):
        return {"reachable": False}
    ttl = re.search(r"ttl=(\d+)", out)
    rtt = re.findall(r"time=([\d.]+)", out)
    return {"reachable": bool(ttl), "ttl": int(ttl.group(1)) if ttl else None,
            "rtt_ms": round(min(float(x) for x in rtt), 1) if rtt else None}


def reverse_dns(ip: str, timeout: float = 2.0) -> str | None:
    with ThreadPoolExecutor(1) as pool:
        try:
            return pool.submit(socket.gethostbyaddr, ip).result(timeout=timeout)[0]
        except Exception:  # noqa: BLE001
            return None


def tcp_open(ip: str, port: int, timeout: float = 0.8) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def scan_ports(ip: str, ports: list[int] | None = None) -> list[int]:
    ports = ports or list(PORTS)
    with ThreadPoolExecutor(32) as pool:
        flags = list(pool.map(lambda p: tcp_open(ip, p), ports))
    return [p for p, ok in zip(ports, flags) if ok]


def parse_http(raw: bytes) -> dict[str, Any]:
    text = raw.decode("utf-8", "replace")
    head, _, body = text.partition("\r\n\r\n")
    info: dict[str, Any] = {}
    status = re.match(r"HTTP/\d\.\d (\d{3})", head)
    if status:
        info["status"] = int(status.group(1))
    server = re.search(r"^server:\s*(.+)$", head, re.I | re.M)
    if server:
        info["server"] = server.group(1).strip()[:120]
    title = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
    if title:
        info["title"] = re.sub(r"\s+", " ", title.group(1)).strip()[:120]
    return info


def _read(sock: socket.socket, limit: int = 16384) -> bytes:
    data = b""
    try:
        while len(data) < limit:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
    except OSError:
        pass
    return data


def _cert_info(der: bytes | None) -> dict[str, Any]:
    if not der:
        return {}
    try:
        from cryptography import x509
        from cryptography.x509.oid import NameOID
        cert = x509.load_der_x509_certificate(der)
        cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        issuer = cert.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
        return {"cert_cn": cn[0].value if cn else None, "cert_issuer": issuer[0].value if issuer else None}
    except Exception:  # noqa: BLE001
        return {}


def http_info(ip: str, port: int, tls: bool, timeout: float = 2.5) -> dict[str, Any]:
    req = f"GET / HTTP/1.0\r\nHost: {ip}\r\nUser-Agent: netManager\r\nConnection: close\r\n\r\n".encode()
    try:
        with socket.create_connection((ip, port), timeout=timeout) as raw:
            raw.settimeout(timeout)
            if tls:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                with ctx.wrap_socket(raw, server_hostname=ip) as s:
                    cert = _cert_info(s.getpeercert(binary_form=True))
                    s.sendall(req)
                    return {**parse_http(_read(s)), **{k: v for k, v in cert.items() if v}}
            raw.sendall(req)
            return parse_http(_read(raw))
    except (OSError, ssl.SSLError):
        return {}


def banner(ip: str, port: int, timeout: float = 2.0) -> str | None:
    try:
        with socket.create_connection((ip, port), timeout=timeout) as s:
            s.settimeout(timeout)
            data = s.recv(256)
    except OSError:
        return None
    text = data.decode("utf-8", "replace").strip()
    return re.sub(r"[^\x20-\x7e]+", " ", text)[:160] or None


# NetBIOS : requête « node status » (NBSTAT) sur le port UDP 137
NBSTAT_QUERY = (b"\x13\x37\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00"
                b"\x20CK" + b"A" * 30 + b"\x00\x00\x21\x00\x01")


def parse_nbstat(data: bytes) -> dict[str, Any]:
    if len(data) < 57:
        return {}
    count = data[56]
    names: dict[str, Any] = {}
    for i in range(count):
        off = 57 + i * 18
        if off + 18 > len(data):
            break
        name = data[off:off + 15].decode("ascii", "replace").strip()
        suffix, flags = data[off + 15], struct.unpack(">H", data[off + 16:off + 18])[0]
        group = bool(flags & 0x8000)
        if suffix == 0x00 and not group:
            names.setdefault("name", name)
        elif suffix == 0x00 and group:
            names.setdefault("workgroup", name)
        elif suffix == 0x03 and not group and name != names.get("name"):
            names.setdefault("user", name)
    return names


def netbios(ip: str, timeout: float = 1.5) -> dict[str, Any]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(NBSTAT_QUERY, (ip, 137))
            return parse_nbstat(s.recv(2048))
    except OSError:
        return {}


# mDNS : requête unicast (RFC 6762 §6.7) envoyée directement au client sur le port 5353


def dns_query(name: str, qtype: int, txid: int = 0x4E4D) -> bytes:
    qname = b"".join(bytes([len(p)]) + p.encode() for p in name.rstrip(".").split(".")) + b"\x00"
    return struct.pack(">HHHHHH", txid, 0, 1, 0, 0, 0) + qname + struct.pack(">HH", qtype, 1)


def _dns_name(data: bytes, off: int, depth: int = 0) -> tuple[str, int]:
    labels: list[str] = []
    while off < len(data) and depth < 20:
        n = data[off]
        if n == 0:
            return ".".join(labels), off + 1
        if n & 0xC0 == 0xC0:
            ptr = struct.unpack(">H", data[off:off + 2])[0] & 0x3FFF
            rest, _ = _dns_name(data, ptr, depth + 1)
            return ".".join(labels + ([rest] if rest else [])), off + 2
        labels.append(data[off + 1:off + 1 + n].decode("utf-8", "replace"))
        off += 1 + n
    return ".".join(labels), off


def parse_dns_answers(data: bytes) -> list[tuple[str, int, Any]]:
    """Réponses (nom, type, valeur) : PTR → nom, TXT → liste de chaînes, A → adresse."""
    if len(data) < 12:
        return []
    qd, an, ns, ar = struct.unpack(">HHHH", data[4:12])
    off = 12
    for _ in range(qd):
        _, off = _dns_name(data, off)
        off += 4
    out: list[tuple[str, int, Any]] = []
    for _ in range(an + ns + ar):
        if off >= len(data):
            break
        name, off = _dns_name(data, off)
        if off + 10 > len(data):
            break
        rtype, _cls, _ttl, rdlen = struct.unpack(">HHIH", data[off:off + 10])
        off += 10
        rdata = data[off:off + rdlen]
        if rtype == 12:
            out.append((name, rtype, _dns_name(data, off)[0]))
        elif rtype == 16:
            txt, i = [], 0
            while i < len(rdata):
                n = rdata[i]
                txt.append(rdata[i + 1:i + 1 + n].decode("utf-8", "replace"))
                i += 1 + n
            out.append((name, rtype, txt))
        elif rtype == 1 and rdlen == 4:
            out.append((name, rtype, socket.inet_ntoa(rdata)))
        off += rdlen
    return out


def _mdns_ask(ip: str, name: str, qtype: int, timeout: float) -> list[tuple[str, int, Any]]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(dns_query(name, qtype), (ip, 5353))
            return parse_dns_answers(s.recv(4096))
    except OSError:
        return []


def mdns(ip: str, timeout: float = 1.5) -> dict[str, Any]:
    rev = ".".join(reversed(ip.split("."))) + ".in-addr.arpa"
    ptr = next((v for _, t, v in _mdns_ask(ip, rev, 12, timeout) if t == 12), None)
    if not ptr:
        return {}
    info: dict[str, Any] = {"name": ptr}
    # modèle annoncé (Apple et quelques autres) : <nom>._device-info._tcp.local, TXT model=…
    short = ptr.removesuffix(".local").removesuffix(".")
    for _, t, v in _mdns_ask(ip, f"{short}._device-info._tcp.local", 16, timeout):
        if t == 16:
            for item in v:
                if item.lower().startswith("model="):
                    info["model"] = item.split("=", 1)[1]
    return info


# UPnP : M-SEARCH unicast, puis lecture de la description XML (uniquement sur l'adresse du client)
SSDP_QUERY = (b"M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
              b"MX: 1\r\nST: upnp:rootdevice\r\n\r\n")


def parse_upnp_xml(xml: bytes) -> dict[str, Any]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return {}
    dev = next((e for e in root.iter() if e.tag.endswith("device")), None)
    if dev is None:
        return {}
    out: dict[str, Any] = {}
    for child in dev:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag in ("friendlyName", "manufacturer", "modelName", "modelNumber", "modelDescription", "deviceType") and child.text:
            out[tag] = child.text.strip()[:120]
    return out


def upnp(ip: str, timeout: float = 1.5) -> dict[str, Any]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(SSDP_QUERY, (ip, 1900))
            reply = s.recv(2048).decode("utf-8", "replace")
    except OSError:
        return {}
    info: dict[str, Any] = {}
    server = re.search(r"^server:\s*(.+)$", reply, re.I | re.M)
    if server:
        info["server"] = server.group(1).strip()[:120]
    loc = re.search(r"^location:\s*(\S+)", reply, re.I | re.M)
    if loc and re.match(rf"https?://{re.escape(ip)}[:/]", loc.group(1)):
        try:
            with urllib.request.urlopen(loc.group(1), timeout=2.5) as r:  # noqa: S310 (adresse du client)
                info.update(parse_upnp_xml(r.read(65536)))
        except Exception:  # noqa: BLE001
            pass
    return info


def snmp_public(ip: str) -> dict[str, Any]:
    """sysDescr / sysName / sysUpTime avec la communauté publique par défaut (jamais celle du réseau)."""
    from .sdk import ConnectionInfo
    from .sdk.snmp import PysnmpSession
    sess = PysnmpSession(ConnectionInfo(host=ip, password="public", timeout=1.5))
    try:
        sess.connect()
        vals = sess.get(["1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.1.5.0", "1.3.6.1.2.1.1.3.0"])
    except Exception:  # noqa: BLE001
        return {}
    finally:
        try:
            sess.close()
        except Exception:  # noqa: BLE001
            pass

    def txt(v: Any) -> str | None:
        if isinstance(v, bytes):
            v = v.decode("utf-8", "replace")
        return str(v).strip()[:200] or None if v is not None else None
    up = vals.get("1.3.6.1.2.1.1.3.0")
    return {k: v for k, v in {
        "descr": txt(vals.get("1.3.6.1.2.1.1.1.0")), "name": txt(vals.get("1.3.6.1.2.1.1.5.0")),
        "uptime_seconds": int(up) // 100 if isinstance(up, (int, float)) or str(up).isdigit() else None,
    }.items() if v}


# ------------------------------------------------------------------ nmap

NMAP_SCRIPTS_DIR = "/usr/share/nmap/scripts"
# scripts de la catégorie « safe » uniquement : lecture d'informations, aucune tentative de connexion ni d'attaque
TCP_SCRIPTS = ["http-title", "http-server-header", "http-generator", "ssl-cert", "smb-os-discovery", "smb2-time",
               "rdp-ntlm-info", "afp-serverinfo", "vnc-info", "rtsp-methods", "cups-info", "sip-methods"]
UDP_SCRIPTS = ["nbstat", "snmp-sysdescr", "snmp-info", "upnp-info", "dns-service-discovery", "ntp-info"]
UDP_PORTS = [53, 67, 69, 123, 137, 161, 500, 1900, 5060, 5353, 5683]


def has_raw_sockets() -> bool:
    """CAP_NET_RAW effectif (worker lancé avec AmbientCapabilities) ou root : scan SYN, UDP et détection d'OS possibles."""
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            cap = next(int(line.split()[1], 16) for line in f if line.startswith("CapEff:"))
        return bool(cap & (1 << 13))
    except (OSError, StopIteration, ValueError):
        return False


def _scripts(names: list[str]) -> list[str]:
    """Option --script limitée aux scripts présents (nmap refuse un nom inconnu)."""
    found = [n for n in names if _exists(f"{NMAP_SCRIPTS_DIR}/{n}.nse")]
    return ["--script", ",".join(found)] if found else []


def _exists(path: str) -> bool:
    try:
        with open(path, "rb"):
            return True
    except OSError:
        return False


def _clean(text: str | None, limit: int = 600) -> str:
    lines = [ln.rstrip() for ln in (text or "").strip("\n").splitlines() if ln.strip()]
    return "\n".join(lines)[:limit]


def parse_nmap_xml(xml: bytes | str) -> dict[str, Any]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return {}
    host = root.find("host")
    if host is None:
        return {}
    out: dict[str, Any] = {"ports": []}
    for addr in host.findall("address"):
        if addr.get("addrtype") == "mac":
            out["mac_vendor"] = addr.get("vendor")
    hn = host.find("hostnames/hostname")
    if hn is not None:
        out["hostname"] = hn.get("name")
    for port in host.findall("ports/port"):
        state = port.find("state")
        if state is None or state.get("state") != "open":
            continue
        entry: dict[str, Any] = {"port": int(port.get("portid")), "proto": port.get("protocol")}
        svc = port.find("service")
        if svc is not None:
            entry["service"] = svc.get("name") or "?"
            for k in ("product", "version", "extrainfo", "ostype", "devicetype"):
                if svc.get(k):
                    entry[k] = svc.get(k)
            if svc.get("tunnel") == "ssl":
                entry["tls"] = True
        scripts = [{"id": s.get("id"), "output": _clean(s.get("output"))} for s in port.findall("script") if s.get("output")]
        if scripts:
            entry["scripts"] = scripts
        out["ports"].append(entry)
    hs = [{"id": s.get("id"), "output": _clean(s.get("output"), 1200)} for s in host.findall("hostscript/script") if s.get("output")]
    if hs:
        out["host_scripts"] = hs
    os_el = host.find("os")
    if os_el is not None:
        matches = []
        for m in os_el.findall("osmatch")[:3]:
            cls = m.find("osclass")
            matches.append({k: v for k, v in {
                "name": m.get("name"), "accuracy": int(m.get("accuracy") or 0),
                "type": cls.get("type") if cls is not None else None, "vendor": cls.get("vendor") if cls is not None else None,
                "family": cls.get("osfamily") if cls is not None else None, "gen": cls.get("osgen") if cls is not None else None,
            }.items() if v not in (None, "")})
        if matches:
            out["os"] = matches
    up = host.find("uptime")
    if up is not None and up.get("seconds"):
        out["uptime_seconds"] = int(up.get("seconds"))
        out["lastboot"] = up.get("lastboot")
    dist = host.find("distance")
    if dist is not None and dist.get("value"):
        out["distance"] = int(dist.get("value"))
    return out


def _run_nmap(args: list[str], timeout: int = 200) -> dict[str, Any]:
    try:
        out = subprocess.run(["nmap", *args, "-oX", "-"], capture_output=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    return parse_nmap_xml(out)


def nmap_scan(ip: str) -> dict[str, Any] | None:
    """Scan nmap : 1000 ports TCP les plus courants (+ UDP ciblé et détection d'OS si sockets bruts disponibles)."""
    if not shutil.which("nmap"):
        return None
    common = ["-Pn", "-n", "-T4", "--max-retries", "2", "--host-timeout", "150s", "-sV", "--version-light"]
    raw = has_raw_sockets()
    tcp_args = [*common, "--top-ports", "1000", *_scripts(TCP_SCRIPTS), ip]
    if raw:
        tcp_args = ["--privileged", "-sS", "-O", "--osscan-guess", "--max-os-tries", "1", *tcp_args]
    else:
        tcp_args = ["-sT", *tcp_args]
    with ThreadPoolExecutor(2) as pool:
        f_tcp = pool.submit(_run_nmap, tcp_args)
        f_udp = pool.submit(_run_nmap, ["--privileged", "-sU", *common, "-p", ",".join(map(str, UDP_PORTS)),
                                        *_scripts(UDP_SCRIPTS), ip]) if raw else None
        tcp = f_tcp.result()
        udp = f_udp.result() if f_udp else {}
    res = {**udp, **tcp}
    res["ports"] = tcp.get("ports", []) + udp.get("ports", [])
    res["host_scripts"] = tcp.get("host_scripts", []) + udp.get("host_scripts", [])
    res["privileged"] = raw
    return res


# ------------------------------------------------------------------ estimation du système


def dhcp_hint(class_id: str | None) -> tuple[str, str] | None:
    """Système annoncé par le client dans sa demande DHCP (option 60, vendor class) : (nom, type)."""
    c = (class_id or "").strip("\x00 ").strip()
    if not c:
        return None
    low = c.lower()
    if low.startswith("msft"):
        return "Windows", "computer"
    m = re.match(r"android-dhcp-(\d+)", low)
    if m:
        return f"Android {m.group(1)}", "phone"
    m = re.match(r"dhcpcd-[\d.]+:linux-([\d.]+)[^:]*:([^:]+)(?::(.+))?", low)
    if m:
        board = c.split(":")[3] if c.count(":") >= 3 else ""
        pi = "Raspberry Pi" if board.upper().startswith("BCM") or "raspberry" in low else board
        return f"Linux {m.group(1)}" + (f" ({pi})" if pi else ""), "computer"
    if low.startswith("dhcpcd"):
        return "Linux / Android (dhcpcd)", "computer"
    if low.startswith("udhcp"):
        return "Linux embarqué (BusyBox)", "embedded"
    m = re.match(r"\d+([A-Za-z]+)\d+([A-Za-z]+\d+?)\d{2}SIP$", c)
    if m:
        return f"Téléphone IP {m.group(1)} {m.group(2)}", "voip"
    if re.match(r"cp-\d+", low) or "ip phone" in low:
        model = re.search(r"CP-\d+\w*", c, re.I)
        return "Téléphone IP Cisco" + (f" {model.group(0).upper()}" if model else ""), "voip"
    if low.endswith("sip"):
        return "Téléphone IP", "voip"
    return None


def guess_os(r: dict[str, Any], vendor: str | None = None, dhcp: dict[str, Any] | None = None) -> dict[str, Any]:
    """Système probable et raisons ; confidence : high | medium | low."""
    ports = {p["port"] for p in r.get("ports", []) if p.get("proto", "tcp") == "tcp"}
    nm = r.get("nmap") if isinstance(r.get("nmap"), dict) else {}
    scripts = {s["id"]: s["output"] for s in nm.get("host_scripts", [])}
    for p in r.get("ports", []):
        for s in p.get("scripts", []):
            scripts.setdefault(s["id"], s["output"])
    texts = " ".join(filter(None, [
        *(p.get("banner") or "" for p in r.get("ports", [])),
        *(p.get("server") or "" for p in r.get("ports", [])),
        *(p.get("product") or "" for p in r.get("ports", [])),
        *(p.get("ostype") or "" for p in r.get("ports", [])),
        r.get("snmp", {}).get("descr"), r.get("upnp", {}).get("server"), r.get("mdns", {}).get("model"),
    ])).lower()
    v = (vendor or "").lower()
    upnp_info = r.get("upnp", {})
    ttl = r.get("ping", {}).get("ttl")
    osm = (nm.get("os") or [{}])[0]

    def res(name: str, conf: str, why: str, kind: str | None = None) -> dict[str, Any]:
        return {"name": name, "confidence": conf, "reason": why, **({"kind": kind} if kind else {})}

    smb = re.search(r"OS:\s*(.+)", scripts.get("smb-os-discovery", ""))
    if smb:
        return res(smb.group(1).strip(), "high", "annoncé par le partage Windows (SMB)", "computer")
    rdp = re.search(r"Product_Version:\s*(\S+)", scripts.get("rdp-ntlm-info", ""))
    if rdp:
        return res(f"Windows (version {rdp.group(1)})", "high", "annoncé par le bureau à distance (RDP)", "computer")
    hint = dhcp_hint((dhcp or {}).get("class_id"))
    if hint:
        return res(hint[0], "high", f"annoncé dans sa demande DHCP (« {(dhcp or {}).get('class_id', '').strip(chr(0))} »)", hint[1])
    for key, label in (("windows", "Windows"), ("ubuntu", "Linux (Ubuntu)"), ("debian", "Linux (Debian)"),
                       ("raspbian", "Linux (Raspberry Pi OS)"), ("openwrt", "OpenWrt"), ("routeros", "MikroTik RouterOS"),
                       ("freebsd", "FreeBSD"), ("synology", "Synology DSM"), ("qnap", "QNAP QTS"),
                       ("android", "Android"), ("cisco ios", "Cisco IOS"), ("darwin", "macOS"), ("mac os", "macOS"), ("ios", "iOS")):
        if re.search(rf"\b{re.escape(key)}\b", texts):
            return res(label, "high", "annoncé par un service (bannière, SNMP ou UPnP)")
    if osm.get("accuracy", 0) >= 95:
        return res(osm["name"], "high", f"empreinte TCP/IP nmap ({osm['accuracy']} %)", osm.get("type"))
    if 62078 in ports:
        return res("iOS / iPadOS", "high", "port de synchronisation Apple (62078) ouvert", "phone")
    if 3389 in ports or {135, 445} <= ports:
        return res("Windows", "high", "services Windows ouverts (RDP / SMB / RPC)", "computer")
    if osm.get("accuracy", 0) >= 85:
        return res(osm["name"], "medium", f"empreinte TCP/IP nmap ({osm['accuracy']} %)", osm.get("type"))
    if 5555 in ports:
        return res("Android", "medium", "débogage Android (adb) ouvert", "phone")
    if {8008, 8009} & ports:
        return res("Google Cast (Chromecast / Android TV)", "medium", "ports Google Cast ouverts", "media")
    if {9100, 515, 631} & ports:
        return res("Imprimante", "medium", "ports d'impression ouverts", "printer")
    if 554 in ports:
        return res("Caméra / enregistreur vidéo", "medium", "flux RTSP ouvert", "camera")
    if "apple" in v:
        return res("macOS / iOS", "medium", "fabricant Apple" + (" et services AirPlay" if {5000, 7000} & ports else ""), "computer")
    if upnp_info.get("manufacturer") or upnp_info.get("modelName"):
        return res(" ".join(filter(None, [upnp_info.get("manufacturer"), upnp_info.get("modelName")])), "medium",
                   "description UPnP", "media")
    if osm.get("name"):
        return res(osm["name"], "low", f"empreinte TCP/IP nmap peu sûre ({osm.get('accuracy')} %)", osm.get("type"))
    if ttl:
        if ttl <= 64:
            return res("Linux / Android / macOS / iOS", "low", f"TTL {ttl} (famille Unix)")
        if ttl <= 128:
            return res("Windows", "low", f"TTL {ttl} (valeur Windows)")
        return res("Équipement réseau / système embarqué", "low", f"TTL {ttl}")
    return res("Inconnu", "low", "aucun indice (client injoignable ou filtré)")


# ------------------------------------------------------------------ analyse complète


def merge_ports(ports: list[dict[str, Any]], nmap_ports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ports des sondes Python (TCP) complétés par nmap (versions, scripts, UDP) ; tri TCP puis UDP."""
    by_key = {("tcp", p["port"]): p for p in ports}
    for np in nmap_ports:
        key = (np.get("proto", "tcp"), np["port"])
        cur = by_key.get(key)
        if cur is None:
            by_key[key] = dict(np)
        else:
            svc = np.get("service")
            cur.update({k: v for k, v in np.items() if k != "service"})
            if svc and svc not in ("unknown", "tcpwrapped"):
                cur["service"] = svc
    return sorted(by_key.values(), key=lambda p: (p.get("proto", "tcp") != "tcp", p["port"]))


def scan(ip: str, vendor: str | None = None, dhcp: dict[str, Any] | None = None) -> dict[str, Any]:
    ipaddress.ip_address(ip)  # refuse tout ce qui n'est pas une adresse IP
    start = time.monotonic()
    with ThreadPoolExecutor(10) as pool:
        f_nmap = pool.submit(nmap_scan, ip)
        f_ping = pool.submit(ping, ip)
        f_dns = pool.submit(reverse_dns, ip)
        f_ports = pool.submit(scan_ports, ip)
        f_nb = pool.submit(netbios, ip)
        f_mdns = pool.submit(mdns, ip)
        f_upnp = pool.submit(upnp, ip)
        f_snmp = pool.submit(snmp_public, ip)
        open_ports = f_ports.result()
        details = {p: pool.submit(http_info, ip, p, p in HTTPS_PORTS) if p in HTTP_PORTS | HTTPS_PORTS
                   else pool.submit(banner, ip, p) if p in BANNER_PORTS else None for p in open_ports}
        ports = []
        for p in open_ports:
            entry: dict[str, Any] = {"port": p, "proto": "tcp", "service": PORTS.get(p, "?")}
            fut = details[p]
            val = fut.result() if fut else None
            if isinstance(val, dict):
                entry.update(val)
            elif val:
                entry["banner"] = val
            ports.append(entry)
        nm = f_nmap.result()
        result: dict[str, Any] = {
            "ip": ip, "ping": f_ping.result(), "dns": f_dns.result(),
            "netbios": f_nb.result(), "mdns": f_mdns.result(), "upnp": f_upnp.result(), "snmp": f_snmp.result(),
        }
    result["ports"] = merge_ports(ports, (nm or {}).get("ports", []))
    if nm is not None:
        result["nmap"] = {k: v for k, v in nm.items() if k != "ports"}
    else:
        result["nmap"] = False
    result["tested"] = 1000 + (len(UDP_PORTS) if nm and nm.get("privileged") else 0) if nm is not None else len(PORTS)
    result["reachable"] = bool(result["ping"].get("reachable") or result["ports"] or result["netbios"] or result["mdns"])
    result["os"] = guess_os(result, vendor, dhcp)
    result["duration_s"] = round(time.monotonic() - start, 1)
    return result
