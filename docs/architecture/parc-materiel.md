# Parc matériel (détail)

Tableau repris à l'identique de l'ancien PLAN.md (version 0.2.1207), avec transport, méthode VLAN par MAC et priorité d'origine.


| Équipement | OS | Plug-in | Transport | VLAN par MAC | Priorité |
|---|---|---|---|---|---|
| Routeur MikroTik RB4011iGS+ | RouterOS 7 | `mikrotik` (pilote *bridge*) | API 8729 (TLS) | dot1x / MAC-auth RADIUS | Haute |
| Switch MikroTik CRS118-8P-4S-IN | RouterOS 6 | `mikrotik` (pilote *switch-chip CRS1xx*) | API 8729 | MAC-based VLAN natif | Haute |
| Switch HP 5130 JG937A (48 PoE + 4×10G) | Comware 7 | `comware` | NETCONF + SSH | MAC-auth RADIUS | Haute |
| Switch HP 2510G-24 | ProCurve | `procurve` | SSH + SNMP | MAC-auth RADIUS | Moyenne |
| Bornes MikroTik cAP ac (RBcAPGi-5acD2nD) | RouterOS 6 | via `mikrotik` (CAPsMAN) | via contrôleur | — | Haute |
| Switch 3Com 4500 PWR (3CR17571-91) | Comware 3 | `comware` minimal ou SNMP générique | Telnet/SSH | non prévu | Basse (décommissionnement) |

Plug-in transverse : **SNMP générique** (lecture seule, IF-MIB / BRIDGE-MIB / Q-BRIDGE-MIB / LLDP-MIB),
repli pour tout équipement inconnu.


