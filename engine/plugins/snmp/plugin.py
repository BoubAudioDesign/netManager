from __future__ import annotations

from netmanager_engine.sdk.snmp import SnmpSwitchPlugin


class GenericSnmpPlugin(SnmpSwitchPlugin):
    name = "snmp"
    writable = False  # équipement inconnu : lecture seule sauf option « write »
