# Conventions de base de données

## Migrations
- Dossier : `web/database/migrations/`.
- Nom : `AAAA_MM_JJ_NNNNNN_<verbe>_<sujet>.php`, où `AAAA_MM_JJ` est la date réelle de développement et `NNNNNN` un compteur du jour qui repart à 000001.
  - Exemples : `2026_12_09_000003_vlans_l3.php`, `2026_12_09_000005_firewall_rules_client_mac.php`.
- Verbes courants : `create_`, `add_`, `group_`, `firewall_`.
- Une migration est écrite pour être rejouable sur une base déjà à jour (`Schema::table`, colonnes `nullable` quand la base existe déjà).
- `down()` doit annuler `up()`.
- Un rattrapage de données (ex. remplissage d'une colonne à partir d'un texte existant) est fait dans la migration, avec une requête `DB::table` et non un modèle Eloquent.

## Tables et colonnes
- Tables de l'application au pluriel, en snake_case : `devices`, `interfaces`, `vlans`, `clients`, `firewall_rules`, `firewall_zones`.
- File de tâches : `net_jobs` (statuts : `queued`, `running`, `done`, `failed`). Journal : `audit_logs`.
- Paramètres : table `settings` (clé / valeur).
- Colonnes JSON pour les listes courtes et structurées : `interfaces.mac_devices`, `vlans.l3`, `firewall_zones.interfaces`. Les listes à rechercher ou à joindre sont des tables.
- Adresses MAC : format `AA:BB:CC:DD:EE:FF`, majuscules, en colonne `mac` (`clients`, `interfaces`) ou `client_mac` (`firewall_rules`).

## Modèle de données
- Le schéma réel est décrit dans [../architecture/modele-de-donnees.md](../architecture/modele-de-donnees.md). Le mettre à jour avec chaque migration qui ajoute une entité.
