# Moteur et tâches

Mis à jour : 2026-12-15. Code : `engine/netmanager_engine/`.

## Services
| Service | Module | Rôle |
|---|---|---|
| `netmanager-api` | `api.py` | API interne FastAPI (127.0.0.1), appelée par Laravel : plug-ins, journal en temps réel des équipements (`GET /devices/{id}/log`) |
| `netmanager-worker` | `worker.py`, `jobs.py`, `firmware.py`, `tftp.py` | Exécute les tâches `queued` ; 4 en parallèle (`NM_WORKERS`), une par équipement. Mises à jour de firmware dans une file à part (`NM_FIRMWARE_WORKERS`, 2) |
| `netmanager-scheduler` | `scheduler.py`, `stats.py` | Collecte périodique, découverte, joignabilité, clients hors ligne, SSID temporaires, agrégation et purge de l'historique du trafic |
| `netmanager-poller` | `poller.py` | Sondage SNMP (10 s par défaut, 10 s à 5 min, `devices.poll_interval` par équipement) : ports, débits, PoE, table MAC ; un point de trafic par sondage |
| `netmanager-traps` | `traps.py` | Récepteur de traps SNMP (UDP 162) |

## Cycle d'une tâche
1. Laravel crée une ligne `net_jobs` en `queued` (`App\Support\Jobs::dispatch`).
2. Le worker la prend (statut `running`) si l'équipement n'a pas déjà une tâche en cours.
3. Le moteur charge le plug-in et exécute l'opération : prévisualisation (`dry_run`) ou application.
4. Résultat écrit dans `result` (dont `changes` et `timings`), statut `done` ou `failed`. Un échec dû à un garde-fou du plug-in (`GuardrailError`) porte `result.guardrail = true` : l'interface propose alors la confirmation renforcée (`force`).
5. Après une application réussie, la base est mise à jour et les pages se rafraîchissent d'elles-mêmes :
   - **modification de port** (`port.set_access`, `port.set_trunk`, `port.set_admin`, `port.set_mac_auth`, `poe.set`, `port.set_description`, éventuellement avec `config.save`) : pas de relecture complète. L'effet des opérations est écrit directement dans `interfaces` (`sync.store_port_ops`), et le sondage SNMP est relancé aussitôt (`poll_requested_at`). Sur les plug-ins CLI, l'état du port vient d'être relu par l'étape « Vérification ». Voisins, clients et compteurs suivent par le sondage SNMP et la collecte périodique. Gain mesuré : environ 11 s sur un HP 5130 ;
   - **relecture complète** (`plugin.collect` puis `store_state`) dans les autres cas : opération hors port (VLAN, SNMP, authentification MAC globale…), renommage d'un port MikroTik (l'interface change de nom), port rallumé sur un équipement sans sondage SNMP (l'état « connecté » ne serait connu qu'à la collecte).

   L'étape « Enregistrement de la configuration » n'apparaît que si l'enregistrement a vraiment lieu (pas sur MikroTik, ni avec le réglage « Ne pas enregistrer automatiquement la configuration »).

### Avancement en direct (`net_job_events`)
- Pendant une tâche lancée depuis l'interface, le worker installe un rapporteur (`sdk/progress.py`) : chaque `progress.step / info / detail / warn / error`
  du moteur, du SDK ou du plug-in devient une ligne de `net_job_events`, écrite sur une connexion séparée (visible même pendant une transaction).
- 3000 événements au plus par tâche (au-delà, les détails sont ignorés). Purge par le planificateur après 2 jours ; suppression avec la tâche.
- Lecture : `GET /jobs/{id}?after=<dernier événement>` ; l'interface (`pollJob`) ouvre la fenêtre de suivi quand la tâche dure plus de 1,5 s.

### Jauge (`net_jobs.progress`)
- `progress.gauge(libellé, fait, total, text)` écrit l'avancement chiffré de l'étape en cours (au plus une fois par seconde) ; `total=None` : durée inconnue, barre animée. Effacée en fin de tâche.
- Affichée au-dessus du journal dans la fenêtre de suivi, et sur la page Firmware.

### Mises à jour de firmware (`firmware_upgrade`, `firmware_reboot`)
- File dédiée : `worker.claim(db, firmware=True)` ne réserve que ces types, dans un fil à part ; les fils ordinaires ne les prennent jamais. La règle « une tâche à la fois par équipement » s'applique toujours.
- Déroulé et serveur TFTP intégré : [fonctionnalité](../fonctionnalites/firmware.md), [décision 0008](../decisions/0008-tftp-integre-file-firmware.md).
- Verrou : `Jobs::dispatch` refuse (HTTP 423) toute tâche autre qu'une lecture (`Jobs::READ_ONLY`) sur un équipement qui a une tâche de firmware en file ou en cours.
- `firmware_check` (RouterOS : dernière version publiée) est une lecture : file ordinaire, permise pendant le verrou.
- RouterOS : `firmware.handle_firmware_upgrade` passe la main à `firmware_routeros.upgrade` quand le plug-in déclare `firmware_kind = "routeros"` ; le redémarrage (`handle_firmware_reboot`) est commun, avec rétrogradation et mise à jour du RouterBOOT (second redémarrage) en plus.

### Journal en temps réel d'un équipement
- `GET /devices/{device}/log` (fenêtre à part) et `GET /devices/{device}/log/feed?cursor=` (opérateurs) : Laravel relaie vers l'API du moteur.
- L'API garde une connexion par équipement ouverte entre deux lectures (la fenêtre interroge toutes les 2 s) et la ferme après 60 s sans lecture.
- Ce n'est pas une tâche : rien dans `net_jobs`, pas d'attente derrière une autre tâche du même équipement.

### Temps mesurés pour une application
Chaque tâche d'application enregistre dans `result.timings` :
- `planification`, `envoi`, `verification`, `enregistrement` (sauvegarde HP) ;
- `synchronisation` (relecture complète de l'équipement après application, absente pour une modification de port) ;
- `sessions` (nombre de sessions envoyées à l'équipement).

Ces valeurs servent à repérer la lenteur : voir [../suivi/avancement.md](../suivi/avancement.md).

## Analyse d'un client (`client_scan`)
- Tâche sans équipement, créée par `POST /clients/{client}/scan` (opérateurs) ; une seule à la fois par client.
- Module `clientscan.py`, sondes lancées en parallèle :
  - Python : ping, DNS inverse, connexion TCP sur 41 ports, bannières, HTTP/HTTPS, NetBIOS, mDNS unicast, UPnP, SNMP `public` ;
  - nmap (deux exécutions parallèles) : TCP `--top-ports 1000` avec `-sV`, `-O` et scripts « safe » ; UDP sur 11 ports avec ses scripts. Le scan SYN, l'UDP et `-O` nécessitent `CAP_NET_RAW` : le worker l'obtient par `AmbientCapabilities` (voir [décision 0004](../decisions/0004-analyse-clients-nmap.md)). Sans cette capacité : repli `-sT`, sans UDP ni empreinte.
- Estimation du système (`guess_os`) : SMB / RDP, puis classe DHCP du client (`clients.dhcp.class_id`), bannières, empreinte nmap, ports caractéristiques, fabricant, TTL.
- Résultat dans `clients.scan` (JSON) et `clients.scanned_at` ; lu par `GET /clients/{id|mac}/details`.
- Lecture seule : rien n'est écrit sur le client ni sur un équipement.

## Bail DHCP des clients
- Le plug-in MikroTik lit, pour chaque bail : `class-id` (option 60), `client-id`, serveur, bail dynamique ou statique, `expires-after`, `last-seen` (`DhcpLease` dans `sdk/models.py`).
- La synchronisation (`sync.py`) les enregistre dans `clients.dhcp` (JSON), avec le nom du routeur.

## Switch sans VLAN (`facts.flat_vlan`)
À la collecte d'un switch, `sync.vlan_unaware` détecte un switch sans aucun port trunk (aucun VLAN taggé sur ses ports) ; `upstream_vlan` relève le VLAN natif (PVID) du port amont et l'enregistre dans `devices.facts.flat_vlan` (`vid`, `device_id`, `via`). Les clients vus non taggés (VLAN 1 ou inconnu) reçoivent ce VLAN, ceux vus avec un autre VLAN le gardent (`flat_client_vlan`), à la collecte comme au sondage SNMP (`poller.store_fdb`). `tagged` : VLAN taggés du port amont (switch transparent).

## Renommage d'un port (`sync.follow_renames`)
À la synchronisation, un port dont le nom d'usine (`interfaces.default_name`) est connu, mais qui porte un autre nom, a été renommé : par netManager ou à la main. `rename_interface` reporte le nouveau nom dans `interfaces` (même ligne, historique conservé), `neighbors` (port local, et port distant vu par les autres équipements), `clients`, `firewall_rules` et `nat_rules` (`in_interface`, `out_interface`) et `firewall_zones.interfaces`.

## Routeur isolé (`devices.isolated`)
`sync.store_state` ne garde que les voisins de l'interface WAN (`wan_neighbors`), enregistre l'équipement et ses interfaces, puis s'arrête : ni VLAN, ni couche 3 (`vlans.l3` de ce routeur remis à vide), ni wifi, ni clients (ceux rattachés à ce routeur sont supprimés). `is_managed` le traite comme non adopté pour situer les clients (`InfraMacs.managed_ports`, voisins LLDP, `poller.store_fdb`). Le sondeur n'enregistre pas sa table MAC et ne lance pas de découverte au branchement d'un port. Côté web, `RouterIsolation::purge` nettoie à l'activation ; `VlanTopology::links` et la liste des routeurs maîtres l'excluent.

## Contrôle de liaison (`linkcheck.py`)
- `linkcheck.evaluate(db, device_id, now)` est appelé après chaque écriture des compteurs de ports : fin de `sync.store_state` (collecte) et `poller.store` (sondage SNMP). Il travaille sur la base, indépendamment des plug-ins.
- Pour chaque port physique connecté : compteurs de référence `link_base_rx` / `link_base_tx` / `link_base_at`. À la fin de la fenêtre (`link_check_seconds`, 30 s par défaut, 10 s minimum, Paramètres → Temps réel), `link_issue` vaut `no_rx` (reçu = 0, émis ≥ 2 Ko), `no_tx` (l'inverse) ou NULL. Une première fenêtre suspecte donne `?no_rx` / `?no_tx` (non affiché), confirmé à la fenêtre suivante ; si l'autre sens a moins de 2 Ko, la fenêtre est prolongée, et au-delà de 10 fenêtres l'alerte est effacée. `no_rx` n'est pas retenu si un client filaire en ligne est appris sur le port (`clients.online`). `link_issue_since` garde le début de l'anomalie. Compteurs remis à zéro : nouvelle fenêtre. Port déconnecté : tout est effacé.
- Tests : `engine/tests/test_linkcheck.py`.

## Changement d'état des ports (`poller.link_events`)
- `poller.store` compare l'état `oper_up` lu en SNMP à celui de la base, pour chaque port physique.
- Port passé déconnecté : `sync.clear_ports` supprime ses voisins (`neighbors`, y compris la forme « bridge/port » MikroTik), vide `interfaces.mac_devices` et passe ses clients filaires hors ligne. `is_uplink` est gardé jusqu'à la collecte suivante.
- Port passé connecté : `Memory.linked_up` le retient, puis une tâche `collect` avec `{"discover": true, "reason": "port connecté : …"}` est mise en file `LINK_UP_DELAY` secondes plus tard (45 s), ou 10 s après la fin d'une collecte en cours. `handle_collect` lance alors aussi `discover_infra_clients`.
- Tests : `engine/tests/test_link_events.py`.

## Indicateur « mise à jour en cours »
- `DeviceController::busyPorts()` liste les ports touchés par les tâches `queued` ou `running` (hors prévisualisations).
- L'interface affiche un sablier sur ces ports, et rafraîchit plus souvent tant qu'il en reste.

## Redémarrage du worker
Un redémarrage interrompt les tâches en cours (statut `failed` « Interrompue (redémarrage du worker) »). Ne pas redémarrer pendant une tâche : voir [../conventions/securite-et-regles.md](../conventions/securite-et-regles.md).

## Journaux
```bash
journalctl -u netmanager-worker -f
```
Chaque tâche apparaît avec son numéro : `Tâche #NNNN apply (équipement N)`, puis `→ done` ou `→ failed`.

## Historique du trafic (`stats.py`)
- **Points bruts** : `poller.store` insère, à chaque sondage, un point (`interface_stats`) pour chaque interface connectée, en une seule requête. `sync.store_state` fait de même à la collecte, pour les équipements sans sondage SNMP (interfaces connectées et interface WAN).
- **Agrégation** : `stats.maintain(db, state)`, appelé à chaque cycle du planificateur, agrège chaque minute (`EVERY`) :
  - `rollup` recalcule chaque palier de `TIERS` (5 min ← brut, 1 h ← 5 min, 1 j ← 1 h) à partir de sa dernière tranche enregistrée, ou du plus ancien point source au premier passage ;
  - requête `INSERT … SELECT … ON DUPLICATE KEY UPDATE`, idempotente ; moyenne pondérée par `samples`.
- **Purge** : `purge`, une fois par heure, par lots de `PURGE_CHUNK` lignes. Points bruts après `stats_raw_hours` (24 h par défaut, borné à 1–168 h) ; paliers après 8 j, 90 j et 2 ans.
- Les paliers sont repris côté web dans `App\Support\Traffic::TIERS` (choix du palier à la lecture) : les deux listes doivent rester identiques. Voir [décision 0010](../decisions/0010-historique-trafic-par-paliers.md).
