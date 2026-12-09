# 0001 — Installation native, sans Docker

Statut : acceptée. Date : 2026 (phase 1).

## Contexte
Le plan retient un serveur Linux (Ubuntu / Debian). Il faut un déploiement simple, mis à jour par un script, et des services faciles à diagnostiquer.

## Décision
Installation directe dans `/opt/netmanager` par `deploy/install.sh` : Apache + mod_php, MariaDB, venv Python, services systemd.

## Conséquences
- Mise à jour par relance du script (idempotent) ; pas d'image à reconstruire.
- Services visibles par `systemctl` et `journalctl`.
- Le serveur doit être installé avec les prérequis (voir [installation](../exploitation/installation.md)).
- Pas d'isolation par conteneur : les services partagent l'utilisateur système du serveur.
