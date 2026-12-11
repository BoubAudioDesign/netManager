# Groupes et droits

Pour les administrateurs. Mis à jour : 2026-12-09.

## Rôles
- **Lecture** : consultation seule (les routes en lecture seule ne modifient rien).
- **Opérateur** : modifications sur les équipements autorisés.
- **Administrateur** : tout, dont les comptes, les identifiants, les verrous de pare-feu et les paramètres.

## Groupes
- Un groupe a une **couleur** et une liste d'**équipements autorisés** (périmètre).
- Un utilisateur rattaché à un groupe ne peut modifier que les équipements de son périmètre. Une action globale (sans équipement précis) lui est refusée, sauf les actions neutres : authentification réseau (endpoints, utilisateurs), exports, suivi d'une tâche, détail d'un client.
- Les équipements connus et les clients reprennent la couleur du groupe auquel ils sont rattachés (carte et liste des clients).
- Les listes regroupées par groupe (devices d’Authentification réseau, clients, comptes des Paramètres) ont des sections repliables d’un clic sur leur en-tête.

## Limites
- Un administrateur n'est jamais restreint par un groupe.
- Le périmètre s'applique aux écritures ; la consultation n'est pas restreinte par le groupe.

Voir aussi : [Authentification réseau](acces-radius.md).
