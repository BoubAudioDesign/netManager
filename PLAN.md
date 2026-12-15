# netManager — Plan de développement

Application web d'administration réseau (Laravel / MariaDB / Python) : découverte, cartographie,
configuration unifiée des équipements via un système de plug-ins.

> **Version 0.2.12151 — état au 15/12/2026.** Phases 0 à 6 réalisées ; phase 7 (routeur) bien avancée : pare-feu, NAT, listes d'adresses et VLAN de niveau 3 faits. Hors plan initial : mise à jour du firmware, trafic historisé, tableaux de bord partagés et écran de contrôle public.
> Point d'avancement détaillé : [docs/suivi/avancement.md](docs/suivi/avancement.md).

## Vision

Une seule interface, sobre (inspirée d'UniFi Network), pour voir et configurer le réseau : équipements,
ports, VLAN, clients, wifi, pare-feu. Chaque équipement est piloté par un plug-in ; l'interface ne
connaît pas les particularités des constructeurs. Toute écriture passe par une prévisualisation, une
sauvegarde de configuration et une trace d'audit.

## Parc géré

| Équipement | Plug-in | Statut |
|---|---|---|
| Routeur MikroTik RB4011iGS+ (RouterOS 7) | `mikrotik` (pilote bridge) | Routeur principal, pare-feu géré |
| Switch MikroTik CRS118 (RouterOS 6) | `mikrotik` (pilote CRS1xx) | En gestion |
| Switch HP 5130 (Comware 7) | `comware` | En gestion |
| Switch HP 2510G-24 (ProCurve) | `procurve` | En gestion |
| Switch Netgear S350 | `netgear` | En gestion (SNMP lecture, SSH écriture) |
| Bornes MikroTik cAP ac | `mikrotik` (CAPsMAN) | En gestion via le contrôleur |
| Switch 3Com 4500 PWR | `comware` minimal ou SNMP | Décommissionnement à confirmer |

Plug-in transverse : **SNMP générique** (lecture seule), repli pour tout équipement inconnu.

## Phases

| # | Phase | Contenu | État |
|---|---|---|---|
| 0 | Cadrage & labo | Versions firmware, SNMP, MikroTik en VM, équipements de test | ✅ |
| 1 | Socle | Laravel + rôles, MariaDB, engine / worker / scheduler, file de jobs, identifiants chiffrés, SDK plug-in, SNMP générique, coque UI | ✅ installation native, sans Docker |
| 2 | Découverte & carte | Découverte via routeur, SNMP, LLDP / MAC, bornes wifi et clients, carte, inventaire | ✅ |
| 3 | Lecture + tableau de bord | Plug-ins en lecture, statistiques, sauvegardes de configuration | ✅ + netgear, temps réel SNMP, trafic historisé, tableaux de bord en widgets |
| 4 | Écriture switching | VLAN, trunks, accès, PoE, diff / apply / rollback | ✅ |
| 5 | VLAN par MAC | FreeRADIUS + SQL, règles MAC → VLAN | ✅ + multi-VLAN |
| 6 | Wifi | CAPsMAN legacy, adoption des bornes, SSID temporaires, QR codes | ✅ |
| 7 | Routeur | IP / VLAN / DHCP / DNS, pare-feu, QoS | 🟠 pare-feu, NAT, listes d'adresses, VLAN (L3, DHCP, propagation) faits ; restauration du pare-feu, adresses IP et routes, baux statiques et DNS, QoS à venir |
| 8 | Finalisation | Installation de plug-ins via l'UI, documentation SDK, durcissement, tests | ⬜ |

Feuille de route détaillée : [docs/suivi/feuille-de-route.md](docs/suivi/feuille-de-route.md).

## Réalisé hors plan initial

| Domaine | Contenu | Depuis |
|---|---|---|
| Firmware | Mise à jour des HP 5130 (images `.ipe`, TFTP intégré) et des MikroTik (téléchargement direct ou paquets, RouterBOOT) | 0.2.12141 |
| Trafic | Sondage de 10 s à 5 min, historique par paliers sur 2 ans, jauges temps réel, liaisons suivies ([décision 0010](docs/decisions/0010-historique-trafic-par-paliers.md)) | 0.2.12151 |
| Tableaux de bord | Widgets, vue switch (charge et VLAN par port), tableaux partagés, lien public pour écran de contrôle ([décision 0011](docs/decisions/0011-tableau-de-bord-public-par-lien.md)) | 0.2.12151 |
| Clients | Fiche détail, analyse réseau (nmap), actions (couper le port, bloquer au pare-feu) | 0.2.1210x |
| Suivi | Fenêtre de suivi des tâches en direct, journal en direct des MikroTik, filtre d'enregistrement du journal | 0.2.1210x – 0.2.12151 |

## Prochaines étapes

1. Phase 7 : adresses IP, interfaces VLAN et routes statiques (page Routeur) ; la restauration du pare-feu en un clic passe en priorité basse.
2. Mesurer les temps d'application réels et optimiser l'étape la plus lente.
3. Terminer le guide utilisateur (captures d'écran).
4. Zones de routage : gérer les réseaux derrière un routeur NAT (aujourd'hui seulement isolés).

Détail et priorités : [feuille de route](docs/suivi/feuille-de-route.md).

## Documentation

Toute la documentation est dans [docs/](docs/README.md), rangée par type :

- **Conventions** (règles de code, nommage, base de données, documentation) : [docs/conventions/](docs/conventions/README.md)
- **Architecture** (services, modèle de données, plug-ins) : [docs/architecture/](docs/architecture/vue-d-ensemble.md)
- **Fonctionnalités** (une page par domaine) : [docs/fonctionnalites/](docs/fonctionnalites/)
- **Exploitation** (installation, déploiement, dépannage) : [docs/exploitation/](docs/exploitation/)
- **Suivi** (avancement, feuille de route, journal des versions) : [docs/suivi/](docs/suivi/)
- **Décisions** (choix techniques datés) : [docs/decisions/](docs/decisions/)

## Choix techniques retenus

- Laravel 13 / PHP 8.3, Vue 3 + Inertia, Tailwind v4 (thème sombre par classe `dark`), Lucide, Cytoscape.js, ECharts.
- Python 3.10+, FastAPI (API interne), file de jobs en table MariaDB.
- FreeRADIUS pour l'attribution dynamique de VLAN par MAC.
- Détail et justification : [docs/decisions/](docs/decisions/).

## Restant à préciser

- Modèle exact du 3Com (`display version`) et échéance de son décommissionnement.
- Versions exactes RouterOS (7.x sur RB4011, 6.x sur CRS118 et cAP).
- Nombre de bornes cAP et leur raccordement (ports, switch).
