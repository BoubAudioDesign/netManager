# netManager

Administration réseau unifiée : découverte, topologie, ports/VLAN/PoE, wifi CAPsMAN — par plug-ins.
Voir [PLAN.md](PLAN.md) pour le plan de développement.

## Structure

| Dossier | Contenu |
|---|---|
| `web/` | Interface Laravel 13 + Inertia + Vue 3 + Tailwind 4 (thème clair/sombre) |
| `engine/` | Moteur Python : SDK plug-in, worker, planificateur, API interne |
| `engine/plugins/mikrotik/` | Plug-in MikroTik (RouterOS 6/7, bridge et CRS1xx, PoE, CAPsMAN) |
| `deploy/` | Script d'installation, services systemd, site Apache |

## Installation (Ubuntu/Debian, dans /opt/netmanager)

Prérequis : Apache + mod_php (8.2+, extensions pdo_mysql, sodium, mbstring, xml, curl), MariaDB, Python 3.10+ (venv).

```bash
# Sur le poste de développement : compiler le front
cd web && npm install && npm run build

# Copier le dépôt dans /opt/netmanager (sans node_modules/vendor/.venv), puis :
sudo bash /opt/netmanager/deploy/install.sh
```

Le script est idempotent (le relancer pour mettre à jour). Il crée :

- la base `netmanager` et son utilisateur, les secrets dans `/etc/netmanager/secrets` ;
- `web/.env` (clé Laravel, clé partagée `NM_SECRET_KEY` PHP/Python) ;
- le venv Python et les services `netmanager-api`, `netmanager-worker`, `netmanager-scheduler` ;
- le site Apache sur le port **8090** (variables `NM_HTTP_PORT`, `NM_API_PORT` pour changer).

Compte initial : `admin@netmanager.local`, mot de passe `ADMIN_PASSWORD` dans `/etc/netmanager/secrets`.

## Premiers pas

1. **Paramètres → Identifiants** : créer l'identifiant API RouterOS (port 8728, ou 8729 avec TLS).
2. **Équipements → Ajouter** : le RB4011, plug-in `mikrotik`, cocher « Routeur principal ».
3. **Équipements → Découvrir** : switches et bornes apparaissent « En attente d'adoption ».
4. **Adopter** : un switch passe en gestion ; une borne cAP est passée en mode CAP vers CAPsMAN.

Sur les MikroTik, activer le service API : `/ip service enable api` (ou `api-ssl` avec certificat).

## Tests du moteur

```bash
cd engine && python -m venv .venv && .venv/bin/pip install -e ".[dev]" && .venv/bin/pytest
```

## Journaux

```bash
journalctl -u netmanager-worker -f          # exécution des tâches
tail -f /opt/netmanager/web/storage/logs/laravel.log
```
