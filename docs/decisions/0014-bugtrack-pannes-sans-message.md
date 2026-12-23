# 0014 — BugTrack : demandes et pannes, sans message d'erreur

Statut : acceptée. Date : 2026-12-23.

## Contexte
Les demandes des utilisateurs et les pannes de netManager doivent être suivies au même endroit que celles des autres applications, dans BugTrack, installé sur un autre serveur. Or un message d'erreur de netManager peut contenir un secret : Laravel recopie les valeurs d'une requête SQL dans le message, et une erreur de plug-in peut citer une commande envoyée à un équipement.

## Décision
- **Bulle d'aide** : élément web fourni par BugTrack, identifié par un jeton de dix minutes signé par netManager (`GET /bugtrack/token`, personne connectée uniquement).
- **Pannes du site et du moteur** : seuls partent le type de l'erreur, les fichiers, lignes et fonctions, et le type de la tâche (`details: false` du client BugTrack). Ni message, ni valeur, ni équipement.
- **Pannes de liaison** avec un équipement : non signalées. Elles décrivent le réseau, pas un défaut de netManager.
- **Facultatif** : sans `BUGTRACK_SECRET`, rien n'est affiché ni envoyé. Une panne de BugTrack ne gêne pas netManager.

## Conséquences
- Un ticket d'erreur donne l'endroit du code, pas les données en cause : il faut lire le journal du serveur pour les retrouver.
- Le serveur netManager et les postes des utilisateurs doivent joindre BugTrack en HTTPS.
- `App\Support\BugTrack` et `netmanager_engine/bugtrack.py` sont des copies des clients du dépôt bugtracker : les mettre à jour ensemble.
