# Modèle de données

Schéma réel, d'après les migrations de `web/database/migrations/` et les modèles de `web/app/Models/`.
Mis à jour : 2026-12-09. Les noms de colonnes sont ceux de la base.

## Équipements et réseau
| Table (modèle) | Rôle |
|---|---|
| `devices` (`Device`) | Équipement : nom, hôte, rôle (`router`, `switch`, `ap`, `other`), plug-in, état d'adoption, identifiants, joignabilité (`reachable`, `reachable_changed_at`), `firewall_changed_at` / `firewall_synced_at` |
| `credentials` (`Credential`) | Identifiants chiffrés (API, SSH, SNMP) |
| `interfaces` (`NetInterface`) | Ports et interfaces : mode (`access`, `trunk`), `pvid`, `tagged_vlans`, PoE, authentification MAC (`mac_auth`, `mac_auth_multi_vlan`), `active_vlans`, `neighbor_name`, `mac_devices` |
| `neighbors` (`Neighbor`) | Voisins LLDP / MNDP |
| `interface_stats` (`InterfaceStat`) | Statistiques agrégées par port |
| `vlans` (`Vlan`) | VLAN : `vid`, `name`, `color`, `l3` (adresse, pool DHCP, options) |
| `config_exports` (`ConfigExport`) | Exports de configuration téléchargeables |

## Clients et accès
| Table (modèle) | Rôle |
|---|---|
| `clients` (`Client`) | Client vu sur le réseau : `mac`, `ip`, `connection` (`wired`, `wifi`), port ou SSID, `online`, `via_uplink`, `alias`, `last_seen_at` |
| `endpoints` (`Endpoint`) | Appareil autorisé (MAC normalisée), rattaché à un groupe |
| `network_users` (`NetworkUser`) | Utilisateur réseau (authentification RADIUS) |
| `groups` (`Group`) | Groupe d'accès : couleur, périmètre d'équipements, valeurs par défaut |
| `radius_auth_log` | Journal des authentifications RADIUS (attribution de VLAN par MAC) |

## Wifi
| Table (modèle) | Rôle |
|---|---|
| `wifi_networks` (`WifiNetwork`) | SSID : VLAN, sécurité, expiration pour les SSID temporaires |

## Pare-feu
| Table (modèle) | Rôle |
|---|---|
| `firewall_rules` (`FirewallRule`) | Règles netManager : `chain`, `action`, source / destination, protocole, ports, `position`, `enabled`, `locked`, `is_zone_default`, `client_mac` (règle de blocage d'un client) |
| `firewall_zones` (`FirewallZone`) | Zones (regroupement de VLAN et de ports), dont la zone « Routeur » |
| `firewall_address_groups` (`FirewallAddressGroup`) | Groupes d'adresses |
| `firewall_port_groups` (`FirewallPortGroup`) | Groupes de ports / services |
| `firewall_snapshots` | Copie des règles lues sur le routeur (sauvegarde avant application) |

## Tâches et journal
| Table (modèle) | Rôle |
|---|---|
| `net_jobs` (`NetJob`) | Tâches : `type`, `device_id`, `user_id`, `payload` (JSON), `result` (JSON, dont `timings`), `status`, dates |
| `audit_logs` (`AuditLog`) | Journal des modifications : utilisateur, action, cible, détails (secrets masqués) |
| `settings` (`Setting`) | Paramètres clé / valeur |
| `users` (`User`) | Comptes : rôle (`operator`, `admin`), groupe |

## Règles de nommage
Voir [../conventions/base-de-donnees.md](../conventions/base-de-donnees.md).
