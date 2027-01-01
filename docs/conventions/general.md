# Conventions générales

## Langue
- Interface, messages à l'utilisateur, docstrings, commentaires, documentation : **français**.
- Identifiants (classes, fonctions, variables, routes, tables, colonnes, clés JSON) : **anglais**.
- Un message d'erreur destiné à l'utilisateur est en français, dans `PluginError` (moteur) ou `ValidationException` / `abort()` (web).

## Nommage
- Fichiers Python : `snake_case.py` ; classes `PascalCase`.
- Fichiers Vue : `PascalCase.vue` dans `Components/` et `Pages/<Domaine>/`.
- Contrôleurs : `<Domaine>Controller.php`, un par domaine.
- Modèles au singulier (`Device`, `NetInterface`, `FirewallRule`) ; tables au pluriel, préfixe `net_` pour les tables de tâches (`net_jobs`).
- Exceptions existantes : `NetInterface` (table `interfaces`) et `NetJob` (table `net_jobs`) portent le préfixe `Net`. Ne pas généraliser ce préfixe aux nouveaux modèles.

## Version
- Fichier `VERSION` au format **`0.2.MMDD`** (mois et jour de la version, ex. `0.2.1207` pour le 7 décembre), suivi d'un numéro de publication du jour si besoin (ex. `0.2.12091` : première publication du 9 décembre). Le chiffre du milieu augmente à chaque nouvelle année pour que les numéros restent croissants : `0.2.MMDD` en 2026, `0.3.MMDD` en 2027 (`0.3.0101` : 1er janvier 2027).
- Le fichier `VERSION` est la seule source : l'interface (`config/netmanager.php`) et le moteur le lisent. Chaque changement de version a son entrée dans [journal-des-versions](../suivi/journal-des-versions.md).
- Le pied de page de l'interface affiche la version et le copyright « © BoubAudioDesign ».
- **Avant chaque commit d'une nouvelle version**, régénérer le PDF du guide utilisateur (`python docs/utilisateur/genere-pdf.py`) et l'inclure dans le commit. Le script lit la version dans `VERSION` ; mettre aussi à jour la ligne « Version du guide » de [00-introduction.md](../utilisateur/00-introduction.md) et du [README du guide](../utilisateur/README.md).

## Commits
- Message court en français ou en anglais, préfixé par la version quand il s'agit d'une version : `v0.2.1207 : version, Netgear SNMP, doublons`.
- Un commit par changement cohérent. Pas de commit sans demande explicite de l'utilisateur.
- **Chaque commit ajoute son entrée en haut de [CHANGELOG.md](../../CHANGELOG.md)**, dans le commit lui-même : date, version (`VERSION`) et résumé en quelques puces. Le détail reste dans le [journal des versions](../suivi/journal-des-versions.md).

## Organisation du dépôt
- `web/` : application Laravel + Inertia (contrôleurs, modèles, pages Vue).
- `engine/` : moteur Python (`netmanager_engine/`), plug-ins (`plugins/`), tests (`tests/`).
- `deploy/` : installation et services. Ne rien mettre de sensible dedans.
- `docs/` : toute la documentation (voir [documentation.md](documentation.md)).
- Fichiers générés (`web/public/build/`, `node_modules/`, `vendor/`, `.venv/`) : jamais commités.
