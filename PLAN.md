# netManager — Plan de développement

Application web d'administration réseau (Laravel / MariaDB / Python) : découverte, cartographie,
configuration unifiée des équipements via un système de plug-ins.

> **Version 0.2.12151 — état au 15/12/2026.** Phases 0 à 6 réalisées, phase 7 (routeur) en cours. Mise à jour du firmware (HP 5130, MikroTik), NAT et listes d'adresses du routeur, trafic (historique par paliers, liaisons) et tableaux de bord en widgets disponibles.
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
| 3 | Lecture + tableau de bord | Plug-ins en lecture, statistiques, sauvegardes de configuration | ✅ + netgear, temps réel SNMP |
| 4 | Écriture switching | VLAN, trunks, accès, PoE, diff / apply / rollback | ✅ |
| 5 | VLAN par MAC | FreeRADIUS + SQL, règles MAC → VLAN | ✅ + multi-VLAN |
| 6 | Wifi | CAPsMAN legacy, adoption des bornes, SSID temporaires, QR codes | ✅ |
| 7 | Routeur | IP / VLAN / DHCP / DNS, pare-feu, QoS | 🟠 pare-feu, NAT et VLAN (L3, DHCP, propagation) faits ; IP, QoS à venir |
| 8 | Finalisation | Installation de plug-ins via l'UI, documentation SDK, durcissement, tests | ⬜ |

Feuille de route détaillée : [docs/suivi/feuille-de-route.md](docs/suivi/feuille-de-route.md).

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
