# Instructions pour l'assistant sur ce dépôt

- Lire [docs/conventions/](docs/conventions/README.md) avant de modifier du code : langue, nommage, ops des plug-ins, migrations, tests.
- Documentation en français ; identifiants, routes et noms de tables en anglais.
- **Mise à jour de la documentation : obligatoire à chaque modification du code ou du comportement**, dans le même travail (pas plus tard) :
  - fonctionnalité ajoutée ou modifiée → page concernée de `docs/fonctionnalites/` ;
  - opération, table, colonne, migration ou plug-in modifié → `docs/architecture/` et `docs/conventions/` si la règle change ;
  - procédure de déploiement, d'installation ou de dépannage → `docs/exploitation/` ;
  - tout changement livré → `docs/suivi/avancement.md` (réalisé / en cours) et `docs/suivi/journal-des-versions.md` (section « Non publié » ou nouvelle version) ;
  - décision technique structurante → nouvelle entrée dans `docs/decisions/`.
- Avant de terminer une tâche qui touche au code, vérifier que la documentation correspond au code et que les liens relatifs existent.
- Écritures sur les équipements réels : uniquement sur autorisation explicite. Prévisualisation (`dry_run`) et commandes de lecture libres.
- Déploiement sur le serveur de test : uniquement quand aucune tâche n'est en cours (`net_jobs` en `running` = 0). Procédure : [docs/exploitation/deploiement.md](docs/exploitation/deploiement.md).
- Pas de secret (mot de passe, clé, phrase de passe Wi-Fi) dans le dépôt ni dans la documentation.
- Pas de commit ni de push sans demande explicite.
- Chaque commit ajoute son entrée en haut de [CHANGELOG.md](CHANGELOG.md) (date, version, résumé), incluse dans le commit.
- Avant chaque commit d'une nouvelle version : régénérer le PDF du guide utilisateur (`python docs/utilisateur/genere-pdf.py`, paquet `markdown` requis) et l'inclure dans le commit.
