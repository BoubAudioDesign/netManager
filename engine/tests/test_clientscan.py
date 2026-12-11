"""Analyse d'un client : décodage des réponses (NetBIOS, DNS/mDNS, HTTP, UPnP) et estimation du système."""
import struct

from netmanager_engine import clientscan as cs


def _nb_entry(name: str, suffix: int, group: bool) -> bytes:
    return name.ljust(15).encode() + bytes([suffix]) + struct.pack(">H", 0x8400 if group else 0x0400)


def test_parse_nbstat_names():
    entries = [_nb_entry("PC-SALON", 0x00, False), _nb_entry("WORKGROUP", 0x00, True), _nb_entry("MICHEL", 0x03, False)]
    data = b"\x00" * 56 + bytes([len(entries)]) + b"".join(entries) + b"\x00" * 6
    assert cs.parse_nbstat(data) == {"name": "PC-SALON", "workgroup": "WORKGROUP", "user": "MICHEL"}
    assert cs.parse_nbstat(b"short") == {}


def test_dns_ptr_and_txt_roundtrip():
    q = cs.dns_query("5.1.168.192.in-addr.arpa", 12)
    name_ptr = b"\xc0\x0c"  # compression : renvoie au nom de la question
    target = b"\x07macbook\x05local\x00"
    answer = name_ptr + struct.pack(">HHIH", 12, 1, 120, len(target)) + target
    txt = b"\x15model=MacBookPro18,3"
    answer2 = name_ptr + struct.pack(">HHIH", 16, 1, 120, len(txt)) + txt
    resp = q[:2] + b"\x84\x00" + struct.pack(">HHHH", 1, 2, 0, 0) + q[12:] + answer + answer2
    res = cs.parse_dns_answers(resp)
    assert res[0] == ("5.1.168.192.in-addr.arpa", 12, "macbook.local")
    assert res[1][2] == ["model=MacBookPro18,3"]


def test_parse_http_and_upnp():
    raw = b"HTTP/1.1 200 OK\r\nServer: lighttpd/1.4\r\n\r\n<html><title>\n Imprimante  HP </title></html>"
    assert cs.parse_http(raw) == {"status": 200, "server": "lighttpd/1.4", "title": "Imprimante HP"}
    xml = (b'<root xmlns="urn:schemas-upnp-org:device-1-0"><device><friendlyName>TV Salon</friendlyName>'
           b'<manufacturer>Samsung</manufacturer><modelName>QE55</modelName></device></root>')
    assert cs.parse_upnp_xml(xml) == {"friendlyName": "TV Salon", "manufacturer": "Samsung", "modelName": "QE55"}
    assert cs.parse_upnp_xml(b"<oops") == {}


def test_guess_os():
    def r(ports=(), ttl=None, **extra):
        return {"ports": [{"port": p, **extra.pop("svc", {})} for p in ports], "ping": {"ttl": ttl}, **extra}

    assert cs.guess_os(r([62078], 64))["name"] == "iOS / iPadOS"
    assert cs.guess_os(r([135, 445], 128))["name"] == "Windows"
    assert cs.guess_os({"ports": [{"port": 22, "banner": "SSH-2.0-OpenSSH_9.2p1 Debian-2"}], "ping": {}})["name"] == "Linux (Debian)"
    assert cs.guess_os(r([9100], 64))["kind"] == "printer"
    assert cs.guess_os(r([], 64), vendor="Apple, Inc.")["name"] == "macOS / iOS"
    low = cs.guess_os(r([], 127))
    assert (low["name"], low["confidence"]) == ("Windows", "low")
    assert cs.guess_os(r())["name"] == "Inconnu"
    assert cs.guess_os({"ports": [], "ping": {}, "snmp": {"descr": "Cisco IOS Software"}})["name"] == "Cisco IOS"


NMAP_XML = """<?xml version="1.0"?><nmaprun><host>
<address addr="192.168.130.20" addrtype="ipv4"/><address addr="AA:BB:CC:00:11:22" addrtype="mac" vendor="Dell"/>
<hostnames><hostname name="pc-compta.lan"/></hostnames>
<ports>
 <port protocol="tcp" portid="445"><state state="open"/><service name="microsoft-ds" product="Microsoft Windows SMB" ostype="Windows"/></port>
 <port protocol="tcp" portid="80"><state state="open"/><service name="http" product="nginx" version="1.24"/>
  <script id="http-title" output="Tableau de bord"/></port>
 <port protocol="tcp" portid="23"><state state="filtered"/></port>
 <port protocol="udp" portid="137"><state state="open"/><service name="netbios-ns"/></port>
</ports>
<os><osmatch name="Microsoft Windows 10 1809 - 21H2" accuracy="98"><osclass type="general purpose" vendor="Microsoft" osfamily="Windows" osgen="10"/></osmatch></os>
<uptime seconds="86400" lastboot="Tue Dec  9 10:00:00 2026"/><distance value="2"/>
<hostscript><script id="smb-os-discovery" output="&#xa;  OS: Windows 10 Pro 19045 (Windows 10 Pro 6.3)&#xa;  Computer name: PC-COMPTA"/></hostscript>
</host></nmaprun>"""


def test_parse_nmap_xml():
    r = cs.parse_nmap_xml(NMAP_XML)
    assert r["mac_vendor"] == "Dell" and r["hostname"] == "pc-compta.lan"
    assert [(p["proto"], p["port"]) for p in r["ports"]] == [("tcp", 445), ("tcp", 80), ("udp", 137)]
    assert r["ports"][1]["scripts"] == [{"id": "http-title", "output": "Tableau de bord"}]
    assert r["os"][0] == {"name": "Microsoft Windows 10 1809 - 21H2", "accuracy": 98, "type": "general purpose",
                          "vendor": "Microsoft", "family": "Windows", "gen": "10"}
    assert (r["uptime_seconds"], r["distance"]) == (86400, 2)
    assert cs.parse_nmap_xml(b"garbage") == {}


def test_guess_os_uses_smb_nmap_and_dhcp():
    nm = cs.parse_nmap_xml(NMAP_XML)
    r = {"ports": nm["ports"], "ping": {}, "nmap": {k: v for k, v in nm.items() if k != "ports"}}
    assert cs.guess_os(r)["name"] == "Windows 10 Pro 19045 (Windows 10 Pro 6.3)"
    r["nmap"].pop("host_scripts")
    r["ports"] = [p for p in r["ports"] if p["port"] == 80]
    g = cs.guess_os(r)
    assert (g["name"], g["confidence"]) == ("Microsoft Windows 10 1809 - 21H2", "high")
    assert cs.guess_os({"ports": [], "ping": {"ttl": 64}}, dhcp={"class_id": "android-dhcp-13"})["name"] == "Android 13"


def test_dhcp_hint():
    assert cs.dhcp_hint("MSFT 5.0") == ("Windows", "computer")
    assert cs.dhcp_hint("dhcpcd-6.7.1:Linux-4.4.38-v7+:armv7l:BCM2709") == ("Linux 4.4.38 (Raspberry Pi)", "computer")
    assert cs.dhcp_hint("udhcp 1.21.0")[1] == "embedded"
    assert cs.dhcp_hint("17Thomson26ST202233SIP") == ("Téléphone IP Thomson ST2022", "voip")
    assert cs.dhcp_hint("Cisco Systems, Inc. IP Phone CP-7811\x00") == ("Téléphone IP Cisco CP-7811", "voip")
    assert cs.dhcp_hint("Switch") is None and cs.dhcp_hint(None) is None


def test_merge_ports():
    py = [{"port": 80, "proto": "tcp", "service": "http", "title": "Accueil"}]
    nm = [{"port": 80, "proto": "tcp", "service": "http", "product": "nginx"}, {"port": 161, "proto": "udp", "service": "snmp"},
          {"port": 22, "proto": "tcp", "service": "ssh"}]
    merged = cs.merge_ports(py, nm)
    assert [(p["proto"], p["port"]) for p in merged] == [("tcp", 22), ("tcp", 80), ("udp", 161)]
    assert merged[1]["title"] == "Accueil" and merged[1]["product"] == "nginx"


def test_scan_rejects_non_ip():
    import pytest
    with pytest.raises(ValueError):
        cs.scan("example.com; rm -rf /")
