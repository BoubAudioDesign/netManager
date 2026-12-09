# Vue d'ensemble

Pour les développeurs qui découvrent le projet. Mis à jour : 2026-12-09.

## Schéma

```
Navigateur ──► Apache (port 8090) ──► PHP / Laravel + Inertia (web/)
                                        │   UI, rôles, validation, audit
                                        │   ne parle jamais aux équipements
                                        ▼
                                     MariaDB  ◄────── FreeRADIUS (SQL, VLAN par MAC)
                                        ▲
                                        │ file de tâches (net_jobs)
engine (FastAPI, API interne) ─ worker (4 tâches en parallèle, une par équipement)
                              ─ scheduler (collecte, découverte, joignabilité, SSID temporaires)
                              ─ poller SNMP (≈ 10 s)  ─ traps (UDP 162)
                                        │
                                        ▼
                         API RouterOS / SSH / SNMP / CLI (Comware, ProCurve, Netgear)
```

## Services systemd
Cinq unités : `netmanager-api`, `netmanager-worker`, `netmanager-scheduler`, `netmanager-poller`, `netmanager-traps`.
Détail : [../exploitation/installation.md](../exploitation/installation.md).

## Rôles des composants
- **Laravel (`web/`)** : interface, authentification, rôles, validation, audit, création des tâches.
- **Moteur (`engine/`)** : exécute les tâches, parle aux équipements par le plug-in adapté.
- **Worker** : prend les tâches `queued` ; une seule tâche à la fois par équipement.
- **Scheduler** : collecte périodique (plus espacée), découverte, joignabilité, nettoyage des clients hors ligne.
- **Poller** : état des ports, débits, PoE, table MAC, en quelques secondes.
- **Traps** : un lien qui passe up/down déclenche un sondage immédiat.
- **FreeRADIUS** : attribue le VLAN d'un appareil à partir de sa MAC (base SQL partagée).

## Modèle « état voulu / état réel »
1. L'utilisateur modifie l'**état voulu**, enregistré dans la base.
2. Le plug-in lit l'**état réel** de l'équipement et calcule un **diff**.
3. Prévisualisation → sauvegarde de la configuration → application → relecture → rollback si échec.
4. La collecte périodique détecte la **dérive** (modification faite à la main sur l'équipement).

Ce modèle est une décision : [../decisions/0002-etat-voulu-reel.md](../decisions/0002-etat-voulu-reel.md).

## Pages liées
- [Modèle de données](modele-de-donnees.md)
- [Moteur et tâches](moteur-et-taches.md)
- [Plug-ins](plugins.md)
- [Points techniques par équipement et fonction](points-techniques.md) (MikroTik, CAPsMAN, SSID temporaires, VLAN par MAC, SNMP, sécurité)
- [Découverte et cartographie](decouverte.md)
- [Interface utilisateur (principes)](interface-utilisateur.md)
- [Parc matériel (détail)](parc-materiel.md)
