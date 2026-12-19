# Modèle de données

Schéma réel, d'après les migrations de `web/database/migrations/` et les modèles de `web/app/Models/`.
Mis à jour : 2026-12-15. Les noms de colonnes sont ceux de la base.

## Équipements et réseau
| Table (modèle) | Rôle |
|---|---|
| `devices` (`Device`) | Équipement : nom, hôte, rôle (`router`, `switch`, `ap`, `other`), position sur la carte (`map_x`, `map_y` ; avec `map_parent_id`, décalage par rapport à l'équipement amont, sinon position absolue d'une racine ; migration `2026_12_14_000002_add_map_parent_id_to_devices`), plug-in, état d'adoption, identifiants, joignabilité (`reachable`, `reachable_changed_at`), `firewall_changed_at` / `firewall_synced_at`, `isolated` (routeur isolé, NAT : ce qui est derrière lui n'est pas intégré ; migration `2026_12_11_000002_add_isolated_to_devices`, [décision 0007](../decisions/0007-routeur-isole-avant-zones-de-routage.md)) ; `poll_interval` (sondage SNMP propre à l'équipement, 10 à 300 s, vide = réglage global ; migration `2026_12_15_000006_add_poll_interval_to_devices`) ; acquittement de panne hors ligne `offline_ack_at`, `offline_ack_seen_at`, `offline_ack_by` (valable tant que `last_seen_at` n'a pas changé, `Device::offlineAcknowledged()` ; migration `2026_12_16_000002_add_offline_ack_to_devices`) ; `facts.ip` : adresses IP, routes et baux DHCP lus à la collecte (`{addresses, routes: {items, total, truncated}, dhcp_servers, leases: {items, total, truncated}}`, page Routeur, non transmis par `Presenter::device`) ; `facts.internet` : liaisons Internet (liste WAN, détection automatique RouterOS, voir [routeur](../fonctionnalites/routeur.md)) ; `facts.qos` : files du routeur lues à la collecte (`{simple, tree, policies, parent, fasttrack}`) ; `qos_down`, `qos_up` : capacité Internet en bit/s (migration `2026_12_19_000001_create_qos_policies`, voir [bande passante](../fonctionnalites/bande-passante.md)) |
| `credentials` (`Credential`) | Identifiants chiffrés (API, SSH, SNMP) |
| `interfaces` (`NetInterface`) | Ports et interfaces : `default_name` (nom d'usine d'un port renommable, MikroTik `default-name` ; migration `2026_12_11_000003_add_default_name_to_interfaces`), mode (`access`, `trunk`), `pvid`, `tagged_vlans`, PoE, authentification MAC (`mac_auth`, `mac_auth_multi_vlan`), `active_vlans`, `neighbor_name`, `mac_devices`, contrôle de liaison (`link_base_rx`, `link_base_tx`, `link_base_at`, `link_issue`, `link_issue_since` ; migration `2026_12_10_000004_interfaces_link_check`) |
| `neighbors` (`Neighbor`) | Voisins LLDP / MNDP, réécrits à chaque collecte ; ceux d'un port déconnecté ou d'un appareil déplacé sont écartés (`sync.current_neighbors`). Port local (`interface_name`) et port distant d'un équipement connu (`remote_interface`) enregistrés sous le nom de l'interface quand l'annonce est une forme courte reconnue (« 48 Interface », « g7 » ; `sync.resolve_port`) |
| `interface_stats` (`InterfaceStat`) | Points bruts de trafic : `interface_id`, `ts`, `rx_bps`, `tx_bps` ; un par sondage SNMP ou par collecte, pour toute interface connectée ; conservés `stats_raw_hours` heures. Voir [Trafic](../fonctionnalites/trafic.md) |
| `interface_stats_rollup` | Trafic agrégé (engine `stats.py`) : `interface_id`, `res` (tranche en s : 300, 3600, 86400), `t` (début de tranche, secondes Unix UTC), `rx_avg`, `tx_avg` (moyennes pondérées), `rx_max`, `tx_max` (pics), `samples` ; clé primaire (`interface_id`, `res`, `t`), conservation 8 j / 90 j / 2 ans ; migration `2026_12_15_000005_create_interface_stats_rollup` |
| `monitored_links` (`MonitoredLink`) | Liaisons suivies (page Trafic) : `name`, `kind` (`trunk`, `internet`, `vpn`, `other`), `interface_id` (suppression en cascade), `invert` (sens inversés), `capacity_in_mbps`, `capacity_out_mbps` (maximum des jauges), `position` ; migration `2026_12_15_000007_create_monitored_links` |
| `vlans` (`Vlan`) | VLAN : `vid`, `name`, `color`, `l3` (adresse, pool DHCP, options) |
| `config_exports` (`ConfigExport`) | Exports de configuration téléchargeables ; un export complet est aussi enregistré avant toute écriture sur un routeur (`jobs.backup_before`, [décision 0013](../decisions/0013-bande-passante-files-simples.md)) |
| `qos_policies` (`QosPolicy`) | Politiques de bande passante d'un routeur : `device_id` (cascade), `target_type` (`client`, `group`, `vlan`, `interface`), `target_ref` (MAC, id de groupe, id de VLAN, nom d'interface ; unique par routeur avec le type), `max_down`, `max_up` (bit/s, vide = sans limite), `priority` (`high`, `normal`, `low`), `enabled`, `comment`, `applied_targets`, `applied_at` ; rendue en file simple `nm-qos-<id>` ; migration `2026_12_19_000001_create_qos_policies`, [décision 0013](../decisions/0013-bande-passante-files-simples.md) |
| `qos_rates` | Débit des files d'un routeur MikroTik, écrit par le sondeur SNMP à chaque sondage : `device_id` (cascade), `kind` (`simple`, `tree`), `name`, `rate_down`, `rate_up` (bit/s, vide pour l'arbre), `updated_at` ; clé primaire (`device_id`, `kind`, `name`) ; lignes de plus de 5 min supprimées ; migration `2026_12_19_000002_create_qos_rates` |

## Clients et accès
| Table (modèle) | Rôle |
|---|---|
| `clients` (`Client`) | Client vu sur le réseau : `mac`, `ip`, `connection` (`wired`, `wifi`), port ou SSID, `online`, `via_uplink`, `alias`, `last_seen_at`, `scan` (dernière analyse, JSON, masqué dans les listes), `scanned_at`, `dhcp` (bail relevé sur le routeur : classe, identifiant, statique, expiration) |
| `endpoints` (`Endpoint`) | Appareil autorisé (MAC normalisée), rattaché à un groupe |
| `network_users` (`NetworkUser`) | Utilisateur réseau (authentification RADIUS) |
| `groups` (`Group`) | Groupe d'accès : couleur, périmètre d'équipements, valeurs par défaut |
| `radius_auth_log` | Journal des authentifications RADIUS (attribution de VLAN par MAC) |

## Wifi
| Table (modèle) | Rôle |
|---|---|
| `wifi_networks` (`WifiNetwork`) | SSID : VLAN, sécurité, expiration pour les SSID temporaires |
| `wifi_access_rules` | Image de la liste d'accès CAPsMAN de chaque contrôleur (listes blanches / noires), dans l'ordre du routeur, remplacée à chaque collecte. `ssid` NULL : tous les SSID ; `mac` NULL : règle générale |

## Pare-feu
| Table (modèle) | Rôle |
|---|---|
| `firewall_rules` (`FirewallRule`) | Règles netManager : `chain`, `action`, source / destination (`src_type` / `dst_type` : `any`, `address`, `list` = liste d'adresses du routeur par son nom ; les groupes d'adresses ont été fusionnés dans les listes, [décision 0009](../decisions/0009-listes-d-adresses-du-routeur.md)), protocole, ports, `position`, `enabled`, `locked`, `is_zone_default`, `client_mac` (règle de blocage d'un client) |
| `firewall_zones` (`FirewallZone`) | Zones (regroupement de VLAN et de ports), dont la zone « Routeur » |
| `firewall_port_groups` (`FirewallPortGroup`) | Groupes de ports / services |
| `firewall_snapshots` | Copie des règles lues sur le routeur (filtrage, NAT, listes d'interfaces, listes d'adresses avec leurs entrées : `address_list_entries`) |
| `address_lists` (`AddressList`) | Listes d'adresses d'un routeur gérées par netManager : `device_id`, `name` (unique par routeur, fixe), `description`, `entries` (JSON `[{address, comment, enabled}]`, toutes les entrées statiques de la liste) ; migration `2026_12_15_000002_create_address_lists` |
| `nat_rules` (`NatRule`) | Règles de NAT netManager : `action` (`dst-nat`, `redirect`, `masquerade`, `src-nat` ; la chaîne s'en déduit), interfaces ou listes d'entrée / sortie, `src_address(_list)`, `dst_address`, `protocol`, `dst_port`, `to_addresses`, `to_ports`, `position`, `enabled`, `locked`, `adopted_from` (règle manuelle reprise, modifiée sur place à la prochaine application) ; migration `2026_12_15_000001_create_nat_rules` |

## Tâches et journal
| Table (modèle) | Rôle |
|---|---|
| `net_jobs` (`NetJob`) | Tâches : `type`, `device_id`, `user_id`, `payload` (JSON), `result` (JSON, dont `timings`), `progress` (JSON : jauge de l'étape en cours, `{label, done, total, percent, text}`, écrite par `progress.gauge` ; migration `2026_12_14_000003_create_firmware_images`), `status`, dates |
| `firmware_images` (`FirmwareImage`) | Images de firmware déposées : `platform` (plug-in : `comware` pour les `.ipe`, `mikrotik` pour les `.npk`), `package` (paquet RouterOS : `routeros`, `wireless`… ; migration `2026_12_14_000004_add_package_to_firmware_images`), `filename` (unique, nom d'origine, celui écrit sur l'équipement), `size`, `md5`, `family` (famille Comware ou architecture RouterOS) et `release` déduites du nom, `notes`, `user_id`. Fichier dans `config('netmanager.firmware_dir')` (`/var/lib/netmanager/firmware`). Mise à jour en attente de redémarrage : `devices.facts.firmware_pending` (`{release, image, previous, at}`, plus `method`, `downgrade`, `channel` pour RouterOS). Dernière version publiée vérifiée (RouterOS) : `devices.facts.firmware_latest` (`{release, channel, at}`) |
| `net_job_events` | Avancement des tâches lancées depuis l'interface : `job_id` (suppression en cascade), `level` (`step`, `info`, `detail`, `warn`, `error`), `message`, `created_at` (ms). Écrit par le worker, lu par la fenêtre de suivi, purgé après 2 jours |
| `audit_logs` (`AuditLog`) | Journal des modifications : utilisateur, action, cible, détails (secrets masqués) |
| `settings` (`Setting`) | Paramètres clé / valeur (dont `journal_skip_success` : types de tâches dont les réussites automatiques ne sont pas gardées dans le journal ; `snmp_poll_interval` : sondage SNMP, 10 à 300 s ; `stats_raw_hours` : conservation des points bruts de trafic, 1 à 168 h) |
| `users` (`User`) | Comptes : rôle (`operator`, `admin`), groupe, `theme`, `dashboard_layout` (JSON, disposition du tableau de bord : `[{id, w}]`, `null` = par défaut ; migration `2026_12_15_000004_add_dashboard_layout_to_users`, voir [interface](interface-utilisateur.md#tableau-de-bord--widgets)), `chart_colors` (JSON `{clé: "#rrggbb"}`, couleurs des graphiques et jauges, `null` = thème ; migration `2026_12_16_000001_add_chart_colors_to_users`) |
| `dashboards` (`SavedDashboard`) | Tableaux de bord enregistrés : propriétaire `user_id`, `name`, `layout` (JSON, même format que `users.dashboard_layout`), `shared` (partagé avec tous, administrateurs), `show_clients` (page publique : nom et IP des clients branchés), `public_token` (lien sans authentification `/d/{jeton}`, unique, null = non publié) ; migration `2026_12_16_000004_create_dashboards`, voir [décision 0011](../decisions/0011-tableau-de-bord-public-par-lien.md) |
| `user_list_orders` | Ordre manuel des listes (glisser-déplacer) : `user_id` (suppression en cascade), `list_key` (identifiant du tableau, ex. `devices`), `ids` (JSON, identifiants des lignes dans l'ordre) ; unique par utilisateur et liste. Écrit par `PUT /me/list-orders/{key}`, partagé avec les pages (`listOrders`) |

## Règles de nommage
Voir [../conventions/base-de-donnees.md](../conventions/base-de-donnees.md).
