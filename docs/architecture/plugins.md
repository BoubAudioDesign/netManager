# Plug-ins

Mis à jour : 2026-12-09. Contrat : `engine/netmanager_engine/sdk/plugin.py` (`SDK_API_VERSION = 1`).

## Principe
Un plug-in sait parler à une famille d'équipements. Le moteur et l'interface ne connaissent que le contrat : l'interface masque les fonctions non supportées.

## Structure d'un plug-in
```
engine/plugins/<nom>/
  manifest.yaml     # identité, correspondance, capacités, options (JSON Schema)
  plugin.py         # classe du plug-in (entrypoint : plugin:NomClasse)
  parsers.py        # lecture de la sortie CLI (si besoin)
  drivers/          # pilotes (ex. mikrotik : bridge, crs1xx)
```

## Manifeste
Champs : `name`, `version`, `api_version`, `description`, `entrypoint`, `vendors`, `match` (`snmp_sysobjectid`, `neighbor_platform`), `transports`, `capabilities`, `drivers`, `options`.

## Plug-ins en place
| Plug-in | Équipements | Transport | Particularités |
|---|---|---|---|
| `mikrotik` | RB4011 (ROS 7), CRS118 (ROS 6), cAP via CAPsMAN | API RouterOS (8728 / 8729) | Pilotes bridge et CRS1xx ; pare-feu ; L3 et DHCP des VLAN ; CAPsMAN |
| `comware` | HP 5130 (Comware 7), base commune avec 3Com 4500 | SSH (CLI) | Relecture après application ; authentification MAC incompatible avec un trunk |
| `procurve` | HP 2510G-24 | SSH, SNMP | Nom de port (`interface n name`) |
| `netgear` | S350 | SNMP (lecture), SSH CLI (écriture) | Topologie par table MAC, sans LLDP |
| `snmp` | Tout équipement SNMP | SNMP (lecture) | Repli pour les équipements inconnus |

## Capacités
`ports`, `vlans`, `trunk`, `poe`, `mac_vlan`, `wifi`, `ip`, `dhcp`, `dns`, `firewall`, `qos`, `backup`, `discovery`.

## Opérations
Une opération est un dictionnaire `{"op": "domaine.action", ...}`. Liste et règles : [../conventions/code-python.md](../conventions/code-python.md).

## Cycle dry-run / apply
- `plan(ops)` renvoie les changements (diff) sans rien modifier.
- `apply(ops)` envoie les changements, relit les opérations vérifiées (`VERIFIED_OPS`), et lève `PluginError` si un changement n'a pas pris effet : rollback.
- L'option `verify` règle la relecture après application ; elle est désactivée par défaut dans les tests.

## Ajouter un plug-in
1. Créer le dossier avec `manifest.yaml` et `plugin.py` ; hériter de la classe de base du SDK.
2. Implémenter les capacités déclarées.
3. Ajouter `engine/tests/test_<nom>.py` avec des faux équipements.
4. Déclarer les options dans `options` (JSON Schema) : le formulaire est généré, aucun code web à écrire.

Décision : [../decisions/0003-plugins-sdk.md](../decisions/0003-plugins-sdk.md).
