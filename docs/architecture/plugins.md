# Plug-ins

Mis à jour : 2026-12-15. Contrat : `engine/netmanager_engine/sdk/plugin.py` (`SDK_API_VERSION = 1`).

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
| `mikrotik` | RB4011 (ROS 7), CRS118 (ROS 6), cAP via CAPsMAN | API RouterOS (8728 / 8729) | Pilotes bridge et CRS1xx ; pare-feu, NAT (`nat.py` : `nat.sync`, `nat.order`, règles `nm#n<id>`) et listes d'adresses (`address_lists.py` : `address_list.sync`) ; L3 et DHCP des VLAN ; adresses IP et routes lues à la collecte et modifiées ponctuellement (`routing.py` : `ip.address.set` / `remove`, `route.set` / `remove`, `dhcp.lease.set` / `remove` ; `facts.extra.ip`, page Routeur ; RouterOS 6 : table par `routing-mark`) ; liaisons Internet (`internet.py` : `internet.detect.set`, `internet.link.set` ; `facts.extra.internet`) ; CAPsMAN ; règles de NAT source relevées (`facts.extra.nat`) |
| `comware` | HP 5130 (Comware 7), base commune avec 3Com 4500 | SSH (CLI) | Relecture après application ; authentification MAC incompatible avec un trunk ; `tagged_vlans` d'un trunk = liste `port trunk permit vlan` exacte, PVID compris s'il y figure (`facts.extra.trunk_permit_list`), appliquée telle quelle par `port.set_trunk` |
| `procurve` | HP 2510G-24 | SSH, SNMP | Nom de port (`interface n name`) |
| `netgear` | S350 | SSH CLI : configuration (VLAN, PVID, noms, PoE coupé, voisins LLDP), écriture relue avant enregistrement ; SNMP : état de fonctionnement, sondage, traps ([décision 0006](../decisions/0006-netgear-cli-reference.md)) ; cages SFP déduites de la description matérielle ENTITY-MIB (« … with 2 SFP Ports » → derniers ports), le type de média n'étant exposé ni dans `ifDescr` ni en MAU-MIB | Voisins LLDP sans adresse IP ; trunk à PVID taggé possible (`trunk_tagged_pvid`) ; connexion SSH d'abord, et si SNMP ne répond pas, **mode SSH seul** : identité (en-tête de `show running-config`), état et compteurs des ports (`show interfaces GigabitEthernet 1-N`), table MAC en CLI, sans vitesse, PoE, sondage ni traps (`facts.extra.snmp` / `snmp_error`, [décision 0015](../decisions/0015-netgear-ssh-prioritaire.md)) ; la CLI ne configure pas SNMP ; sans compte SSH, tout en SNMP et topologie par table MAC seulement |
| `snmp` | Tout équipement SNMP | SNMP (lecture) | Repli pour les équipements inconnus |

## Capacités
`ports`, `vlans`, `trunk`, `poe`, `mac_vlan`, `wifi`, `ip`, `dhcp`, `dns`, `firewall`, `qos`, `backup`, `discovery`, `log` (journal de l'équipement lisible en temps réel : méthode `read_log`).

Capacité `log` : `read_log(cursor, limit)` renvoie `{"entries": [{id, time, level, topics, message}], "cursor"}` ; sans curseur, les dernières
entrées ; avec curseur, seulement les nouvelles. Implémentée par `mikrotik` (`/log`). L'API du moteur l'expose
(`GET /devices/{id}/log`) pour la fenêtre « Journal en direct » ; la connexion reste ouverte entre deux lectures.

## Avancement des tâches
Le SDK fournit `progress` (`from netmanager_engine.sdk import progress`) : `progress.step()` (étape, vue synthétique),
`progress.info()` (résultat), `progress.detail()` (lecture, commande : vue détaillée), `progress.warn()`, `progress.error()`.
Les messages s'affichent en direct dans la fenêtre de suivi de l'interface. Déjà fait par le SDK : chaque changement appliqué
(description + commande), planification, vérification, enregistrement, annulation, et les transports (lectures RouterOS,
commandes CLI, tables SNMP). Hors tâche (tests, API), les appels ne font rien.

Jauge : `progress.gauge(libellé, fait, total, text=…)` met à jour la barre d'avancement de l'étape en cours (colonne
`net_jobs.progress`, au plus une écriture par seconde) ; `total=None` pour une durée inconnue, `progress.gauge(None)` l'efface.

## Mise à jour du firmware
Méthodes facultatives d'un plug-in, appelées par `netmanager_engine/firmware.py` (tâches `firmware_upgrade` et
`firmware_reboot`, [décision 0008](../decisions/0008-tftp-integre-file-firmware.md)) :

| Méthode | Rôle |
|---|---|
| `firmware_status()` | `{version, release, family, model, boot: {current, main, backup}, files: {nom: taille}, free, total}` |
| `firmware_save()` | Enregistrement de la configuration (Comware : `save force`) |
| `firmware_fetch(serveur, nom, timeout, tick, on_output)` | L'équipement télécharge l'image depuis le serveur TFTP intégré |
| `firmware_install(nom, timeout, tick, on_output)` | Image de démarrage principale (Comware : `boot-loader file flash:/X.ipe all main`) |
| `firmware_delete(nom)` | Suppression d'un fichier de la flash |
| `firmware_reboot()` | Redémarrage (la configuration vient d'être enregistrée) |

Implémentées par `comware` (Comware 7, `facts.extra.firmware_upgrade`). Les commandes longues ou à confirmation
passent par `NetmikoSession.interact(commande, réponses, timeout, on_output, tick, disconnect_ok)` : sortie lue au fil
de l'eau, questions `[Y/N]` répondues d'après une liste d'expressions régulières, fin au retour de l'invite ou à la
coupure de session (redémarrage).

`mikrotik` (`plugins/mikrotik/upgrade.py`, classe `RouterOsFirmware`) déclare `firmware_kind = "routeros"` : le
déroulé est alors celui de `netmanager_engine/firmware_routeros.py` (pas d'installation séparée, paquets installés au
redémarrage). Méthodes propres :

| Méthode | Rôle |
|---|---|
| `firmware_status()` | `{version, release, major, model, family (architecture des .npk), packages, extras, files, file_ids, ram_root, free, free_memory, channel, latest, routerboot: {current, upgrade}}` |
| `firmware_save(nom)` | `/system backup save` |
| `firmware_check(canal, tick)` | `/system package update check-for-updates` (le canal n'est changé que s'il est donné) |
| `firmware_download(on_status, tick)` | `/system package update download`, pourcentage suivi |
| `firmware_fetch(…)` | `/tool fetch mode=tftp` depuis le serveur TFTP intégré |
| `firmware_reboot(downgrade=False)` | `/system reboot` ou `/system package downgrade` |
| `routerboot_upgrade()` | `/system routerboard upgrade` |
| `mgmt_port()` | Port API suivi pendant le redémarrage (8728 / 8729) |

Les commandes longues passent par `LibrouterosClient.stream(chemin, commande, on_reply, tick, timeout)` : chaque
réponse intermédiaire de l'API est transmise dès réception (librouteros ne les rend qu'à la fin).
Nouveaux `facts.extra` du plug-in : `npk_arch`, `ros_packages` (paquets à mettre à jour avec routeros),
`routerboot_upgrade`, `firmware_upgrade`.

## Informations de l'équipement (`facts.extra`)
Indicateurs lus par l'interface : `mac_auth_supported`, `mac_auth_multi_vlan_supported`, `snmp_configurable`, `config_save`, `poe`, `firmware_upgrade`…
`mac_auth_issue` : message (ou `None`) quand des ports sont en authentification MAC mais que des réglages globaux manquent
sur l'équipement ; l'interface affiche alors une alerte et propose l'opération `mac_auth.ensure` (implémentée par `comware`).
`bridges` (`mikrotik`, pilote bridge) : bridges de l'équipement `{name, vlan_filtering, ports}`, avec le bridge par défaut en premier (celui qui porte le plus de ports parmi ceux qui filtrent les VLAN). Les opérations `vlan.propagate` et `vlan.l3` acceptent un paramètre `bridge`.
`qos` (`mikrotik`, module `qos.py`) : files simples et arbre de files, files `nm-qos-<id>` de netManager, file de capacité, état du fasttrack. Opérations `qos.*` : voir [bande passante](../fonctionnalites/bande-passante.md).

## Opérations
Une opération est un dictionnaire `{"op": "domaine.action", ...}`. Liste et règles : [../conventions/code-python.md](../conventions/code-python.md).

Option `save` (`DevicePlugin.options`, vrai par défaut) : enregistrement de la configuration de démarrage dans `commit` (plug-ins CLI : Comware, ProCurve, Netgear). `jobs.open_plugin` la met à faux quand le réglage `skip_config_save` est actif ; `jobs.mark_config_saved` tient alors `facts.config_unsaved` à jour. Une opération `config.save` (bouton « Enregistrer la config ») enregistre toujours.

`port.set_description` (nom du port) : description du port sur la plupart des plug-ins. Sur `mikrotik`, renommage de l'interface (`/interface/ethernet set name=<nom d'usine>-<nom>`, fonction `port_name`). Le plug-in renseigne `Interface.default_name` (nom d'usine, `default-name`), qui sert au numéro affiché et au suivi du renommage. Dans une tâche, les opérations `port.set_description` passent en dernier (`jobs.handle_apply`) : les autres visent encore l'ancien nom.

## Cycle dry-run / apply
- `plan(ops)` renvoie les changements (diff) sans rien modifier.
- `apply(ops)` envoie les changements, relit les opérations vérifiées (`VERIFIED_OPS`), et lève `PluginError` si un changement n'a pas pris effet : rollback.
- L'option `verify` règle la relecture après application ; elle est désactivée par défaut dans les tests.

## Ajouter un plug-in
1. Créer le dossier avec `manifest.yaml` et `plugin.py` ; hériter de la classe de base du SDK.
2. Implémenter les capacités déclarées. Si l'équipement a un journal consultable (log en mémoire, `show logging`…), implémenter `read_log` et déclarer `log`.
3. Remplir `rx_bytes` / `tx_bytes` de chaque port (`Interface`) dès que l'équipement les fournit : le contrôle de liaison (câble suspect) en dépend. Sans eux, le port n'est pas surveillé, sauf si le sondage SNMP les relève.
4. Signaler les étapes longues propres au plug-in avec `progress.step()` / `progress.detail()` (le SDK couvre déjà les changements et les transports).
5. Ajouter `engine/tests/test_<nom>.py` avec des faux équipements.
6. Déclarer les options dans `options` (JSON Schema) : le formulaire est généré, aucun code web à écrire.

Décision : [../decisions/0003-plugins-sdk.md](../decisions/0003-plugins-sdk.md).
