# Conventions de documentation

## Où écrire
| Quand | Où |
|---|---|
| Comment une fonction fonctionne, pour l'utilisateur | `docs/fonctionnalites/<domaine>.md` |
| Comment le code est organisé | `docs/architecture/` |
| Règle à respecter en codant | `docs/conventions/` |
| Procédure d'installation, de déploiement, de dépannage | `docs/exploitation/` |
| État d'avancement, à-faire, historique de versions | `docs/suivi/` |
| Pourquoi un choix a été fait | `docs/decisions/` (un fichier par décision) |

## Nommage
- Fichiers en minuscules, mots séparés par des tirets, sans accent : `ports-poe.md`, `acces-radius.md`.
- Décisions numérotées : `0001-installation-native.md`, `0002-etat-voulu-reel.md`. Le numéro ne change jamais.

## Contenu d'une page
Chaque page commence par :
1. un titre et une phrase qui dit à qui elle s'adresse ;
2. la date de dernière mise à jour (`Mis à jour : AAAA-MM-JJ`) ;
3. les liens vers les pages voisines.

Les gabarits sont dans [docs/modeles/](../modeles/) (fonctionnalité, décision).

## Liens
- Liens relatifs uniquement (`../architecture/plugins.md`), jamais de chemin absolu du poste.
- Avant de terminer une modification de documentation, vérifier qu'aucun lien ne pointe vers un fichier inexistant.

## Quand mettre à jour
- Une fonctionnalité ajoutée ou modifiée : sa page `fonctionnalites/` et `suivi/avancement.md`.
- Une version publiée : une entrée dans `suivi/journal-des-versions.md`.
- Un commit : une entrée en haut de `CHANGELOG.md` (racine du dépôt).
- Une décision structurante : une nouvelle entrée dans `decisions/`, sans réécrire l'ancienne (la remplacer par une nouvelle, en la marquant).
- Ne pas documenter les secrets, mots de passe, clés ou adresses réelles de clients.
