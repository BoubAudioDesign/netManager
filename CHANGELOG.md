# Changelog

Une entrée par commit, la plus récente en haut, ajoutée **dans le commit lui-même** : date, version (`VERSION`) et résumé de ce que le commit apporte. Le détail de chaque version (cas d'origine, tables, opérations) se trouve dans le [journal des versions](docs/suivi/journal-des-versions.md). Règle : [conventions générales](docs/conventions/general.md#commits).

## 2026-12-11 — 0.2.12111
- Ajout de ce changelog, à mettre à jour à chaque commit.

## 2026-12-11 — 0.2.12111 (commit `7dd8e47`)
- Carte :
  - liaisons orientées de l'amont vers l'aval ;
  - charge mesurée sur le port amont, avec deux flèches colorées de part et d'autre du libellé ;
  - liens WAN vers « Internet » ;
  - informations au centre de la liaison ;
  - noms de ports LLDP normalisés.
- Routeur isolé (NAT) : option `devices.isolated` et détection du NAT MikroTik. Les zones de routage distinctes sont inscrites à la feuille de route (décision 0007).
- Switch sans port trunk : ses clients sont rattachés au VLAN natif du port amont.
- Clients :
  - adresse IP choisie selon l'ARP, le bail et le sous-réseau du VLAN, avec signalement des incohérences ;
  - emplacement corrigé ;
  - les entrées ARP périmées ne recréent plus un équipement décommissionné.
- Notifications affichées une seule fois.
- Listes : réordonnables par glisser-déplacer, sections repliables.
- Fenêtre de suivi des tâches et journal en direct des équipements MikroTik.
- Fiche client avec analyse réseau (nmap).
- Contrôle de liaison.
- Netgear S350 lu en ligne de commande.
- Réparation de l'authentification MAC Comware.
- Version 0.2.12101 (10/12) incluse : liste des clients par groupe, « Authentification réseau ».

## 2026-12-09 — 0.2.12091 (commit `ae6730d`)
- Pare-feu (blocage de client), VLAN (L3, DHCP, propagation sélective), actions sur les clients, ports, groupes d'accès.
- Documentation restructurée dans `docs/`.

## 2026-12-07 — 0.2.1207 (commits `e72b0e7`, `230122d`)
- Numéro de version, SNMP Netgear, doublons, bornes CAPsMAN.

## 2026-11-22 — avant versionnement (commits `1b3cf9e`, `215efe3`)
- Premier commit, puis module HP (Comware / ProCurve).
