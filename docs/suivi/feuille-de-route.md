# Feuille de route

Mis à jour : 2026-12-15. Phases du [plan](../../PLAN.md).

| Phase | Contenu restant | Priorité |
|---|---|---|
| 7 — Routeur | DNS local : entrées statiques, serveurs amont (baux DHCP statiques et serveurs DHCP par VLAN faits) | Moyenne |
| 7 — Routeur | Bande passante : reprise des files faites à la main (queue tree MainGW) en politiques netManager | Basse |
| 7 — Routeur | Restauration d'une sauvegarde du pare-feu en un clic (abaissée le 15/12, après les adresses IP et les routes) | Basse |
| Sauvegardes | Export quotidien automatique de la configuration | Moyenne |
| Pare-feu | Autres équipements que MikroTik | Basse |
| VLAN | Suppression d'un VLAN sur les équipements | Moyenne |
| Mesure | Mesurer les temps d'application réels et optimiser le plus lent | Haute |
| Firmware | Valider sur un MikroTik réel la méthode manuelle (paquets en TFTP) et la rétrogradation | Moyenne |
| Documentation | Captures d'écran du guide utilisateur | Moyenne |
| 8 — Finalisation | Installation de plug-ins via l'interface, documentation du SDK, durcissement, tests | Basse |
| Zones de routage | Réseaux distincts derrière des routeurs NAT, chacun avec ses VLAN, clients et carte (voir ci-dessous) | Moyenne |

## Pistes proposées (à valider)

Idées apparues pendant les derniers développements, non décidées :

- **Seuils d'utilisation réglables** : aujourd'hui fixes (jauges 80 / 95 %, carte 30 / 70 %).
- **Couleur automatique des VLAN** sans couleur, distincte pour chacun (bordures des ports).
- **HTTPS** sur le serveur : presse-papiers moderne, et lien public du tableau de bord moins exposé sur le réseau.
- **Cache atomique** (base de données ou Redis au lieu du cache fichier) pour pouvoir limiter à nouveau le débit des routes publiques ([décision 0011](../decisions/0011-tableau-de-bord-public-par-lien.md)).
- **Widgets port et liaison** teintés quand leur équipement est hors ligne, comme la vue switch.

## Zones de routage distinctes (étape future)

Aujourd'hui, un routeur qui fait du NAT vers un autre réseau (ex. GW-BAD-1) peut seulement être **isolé** : tout ce qui est derrière lui est ignoré ([décision 0007](../decisions/0007-routeur-isole-avant-zones-de-routage.md)). L'étape suivante consiste à gérer ce réseau comme une **zone de routage** à part entière.

- **Zone** : nouvelle entité (`routing_zones` : nom, couleur, routeur de bordure, description). La zone principale existe d'office (routeur principal) ; un routeur isolé devient le routeur de bordure d'une nouvelle zone.
- **Rattachement** : chaque équipement appartient à une zone (`devices.zone_id`). Il est déduit du routeur de bordure et des liens LLDP / table MAC côté réseau local, et peut être corrigé à la main. Côté WAN, le routeur de bordure reste visible dans la zone parente.
- **VLAN par zone** : le numéro de VLAN n'est plus unique globalement mais par zone (`vlans.zone_id`, clé unique `zone_id` + `vid`). Couche 3, DHCP, propagation, pare-feu et choix du routeur maître se font dans la zone. Le même numéro peut désigner deux réseaux différents (VLAN 1, 210…).
- **Clients par zone** : une adresse MAC est située dans la zone où elle est vue (`clients.zone_id`). ARP, baux DHCP et contrôle de cohérence des adresses IP utilisent les sous-réseaux de la zone. Les doublons d'adresses IP entre zones (192.168.0.x des deux côtés) ne sont plus des incohérences.
- **Découverte** : la découverte part du routeur principal et de chaque routeur de bordure. Un équipement découvert derrière un routeur de bordure est créé dans sa zone.
- **Carte** : une vue par zone, ou une vue d'ensemble où chaque zone est un cadre relié à sa zone parente par le routeur de bordure (le lien WAN).
- **Interface** : sélecteur de zone dans les listes (équipements, clients, VLAN, authentification réseau), filtre par défaut sur la zone principale.
- **Authentification réseau (RADIUS)** : affectation d'un VLAN par zone (un appareil autorisé reçoit le VLAN de la zone du switch qui l'authentifie).
- **Migration** : création de la zone principale, rattachement de tous les équipements existants, puis conversion de chaque routeur isolé en routeur de bordure d'une zone. Les données ignorées jusque-là sont relues à la collecte suivante.
- **Prérequis** : décision d'architecture (numérotation des VLAN par zone, impact sur la propagation et sur RADIUS), revue des requêtes qui supposent un VLAN unique par numéro (`vlans.vid`, `clients.vlan`, `endpoints.vlan`).

Hors plan, à confirmer : modèle exact du 3Com 4500 et date de son décommissionnement ; versions RouterOS exactes.

## Phases d'origine (durées indicatives)

Tableau repris à l'identique de l'ancien PLAN.md (version 0.2.1207). Les durées sont des estimations pour un développeur seul.

| # | Phase | Contenu | Durée indicative* |
|---|---|---|---|
| 0 | Cadrage & labo | Versions firmware, activation SNMP, MikroTik CHR en VM, port/switch de test | 1 sem. |
| 1 | Socle | Docker Compose, Laravel + auth + rôles, schéma MariaDB, engine/worker/scheduler Python, file de jobs, coffre d'identifiants, **SDK plug-in**, plug-in SNMP générique, **coque UI** (navigation, thème clair/sombre, composants de base) | 3–4 sem. |
| 2 | Découverte & carte | Découverte via routeur, identification SNMP, LLDP/MAC, **découverte des bornes wifi (CAPsMAN + MNDP) et de leurs clients**, carte, inventaire | 3 sem. |
| 3 | Lecture seule + dashboard | Plug-ins `mikrotik`, `comware`, `procurve` en lecture ; collecte stats ; tableau de bord unifié des ports ; sauvegardes de config | 3 sem. |
| 4 | Écriture switching | VLAN, trunks, ports d'accès, ouverture/fermeture, PoE ; diff / apply / rollback ; pilotes bridge et CRS1xx | 5–6 sem. |
| 5 | VLAN par MAC | FreeRADIUS + SQL, UI des règles, MAC-based VLAN CRS118 | 2 sem. |
| 6 | Wifi | CAPsMAN legacy (SSID, VLAN, sécurité), **adoption des bornes**, SSID temporaires + scheduler + filet de sécurité | 3 sem. |
| 7 | Routeur | IP / VLAN / DHCP / DNS → firewall (éditeur de règles ordonnées) → QoS / queues | 4–6 sem. |
| 8 | Finalisation | Installation plug-ins via UI, documentation SDK, durcissement, tests | 2 sem. |


\* Estimations pour un développeur seul. **Valeur utilisable dès la fin de la phase 3**
(inventaire, carte, supervision) sans aucun risque d'écriture sur le réseau.
