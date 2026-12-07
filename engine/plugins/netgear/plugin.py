"""Netgear S350 : SNMP standard, avec mise en forme spécifique du modèle et des ports."""
from __future__ import annotations

import re

from netmanager_engine.sdk import DeviceFacts
from netmanager_engine.sdk.snmp import SnmpSwitchPlugin, SwitchModel

MODEL_RE = re.compile(r"\b((?:GS|GC|MS|XS|JGS)\d{3}[A-Z]*(?:v\d)?)\b")


class NetgearS350Plugin(SnmpSwitchPlugin):
    name = "netgear"
    vendor = "Netgear"
    writable = True
    # constaté sur GS310TP 1.0.5.12 : écritures appliquées en différé (~1 s), une variable par requête ;
    # réécrire la liste des membres d'un VLAN repasse ses ports en taggé ; le PVID écrit n'est appliqué qu'une
    # fois le port non taggé dans ce VLAN
    sequential_sets = True
    egress_resets_untagged = True
    pvid_deferred = True

    def facts(self) -> DeviceFacts:
        f = super().facts()
        descr = f.extra.get("sys_descr", "")
        if m := MODEL_RE.search(f"{f.model} {descr}"):
            f.model = m.group(1)
        if not f.os_version and (v := re.search(r"(\d+\.\d+\.\d+\.\d+)", descr)):
            f.os_version = v.group(1)
        return f

    def model(self) -> SwitchModel:
        """Les S350 exposent ifName « g1 »… ; sinon on nomme « Port N » d'après ifDescr."""
        m = super().model()
        for ifx, name in list(m.if_name.items()):
            if p := re.search(r"Port:?\s*(\d+)", name or "", re.IGNORECASE):
                m.if_name[ifx] = f"g{p.group(1)}"
        return m
