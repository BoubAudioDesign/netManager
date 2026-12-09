# Feuille de route

Mis à jour : 2026-12-09. Phases du [plan](../../PLAN.md).

| Phase | Contenu restant | Priorité |
|---|---|---|
| 7 — Routeur | NAT (redirections de ports, masquerade) | Haute |
| 7 — Routeur | Restauration d'une sauvegarde du pare-feu en un clic | Haute |
| 7 — Routeur | Adresses IP, interfaces VLAN, routes statiques | Haute |
| 7 — Routeur | Serveurs DHCP par VLAN, baux statiques, DNS local | Moyenne |
| 7 — Routeur | QoS (simple queues, queue tree) | Basse |
| Sauvegardes | Export quotidien automatique de la configuration | Moyenne |
| Pare-feu | Autres équipements que MikroTik | Basse |
| VLAN | Suppression d'un VLAN sur les équipements | Moyenne |
| Mesure | Mesurer les temps d'application réels et optimiser le plus lent | Haute |
| 8 — Finalisation | Installation de plug-ins via l'interface, documentation du SDK, durcissement, tests | Basse |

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
