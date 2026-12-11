# netManager

Administration réseau unifiée : découverte, topologie, ports / VLAN / PoE, wifi CAPsMAN, pare-feu, clients —
par plug-ins constructeur.

- Plan et phases : [PLAN.md](PLAN.md)
- Documentation complète : [docs/README.md](docs/README.md)
- Conventions de développement : [docs/conventions/](docs/conventions/README.md)
- Historique des commits : [CHANGELOG.md](CHANGELOG.md)

## Structure du dépôt

| Dossier | Contenu |
|---|---|
| `web/` | Interface Laravel 13 + Inertia + Vue 3 + Tailwind 4 (thème clair / sombre) |
| `engine/` | Moteur Python : SDK plug-in, worker, planificateur, poller, traps, API interne |
| `engine/plugins/` | Plug-ins : `mikrotik`, `comware`, `procurve`, `netgear`, `snmp` |
| `deploy/` | Script d'installation, services systemd, site Apache, configuration FreeRADIUS |
| `docs/` | Documentation (conventions, architecture, fonctionnalités, exploitation, suivi) |

## Installation (Ubuntu / Debian, dans /opt/netmanager)

Voir [docs/exploitation/installation.md](docs/exploitation/installation.md).

```bash
# Sur le poste de développement : compiler l'interface
cd web && npm install && npm run build

# Copier le dépôt dans /opt/netmanager (sans node_modules, vendor, .venv), puis :
sudo bash /opt/netmanager/deploy/install.sh
```

Le script est idempotent. Compte initial : `admin@netmanager.local`, mot de passe dans
`/etc/netmanager/secrets` (jamais dans le dépôt).

## Tests du moteur

```bash
cd engine && python -m venv .venv && .venv/bin/pip install -e ".[dev]" && .venv/bin/pytest
```

## Journaux

```bash
journalctl -u netmanager-worker -f          # exécution des tâches
tail -f /opt/netmanager/web/storage/logs/laravel.log
```
