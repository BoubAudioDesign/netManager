# 0011 — Tableau de bord publié par lien, sans authentification

Statut : acceptée. Date : 2026-12-16.

## Contexte
Un tableau de bord doit pouvoir rester affiché en continu sur un écran de contrôle. Sur ce poste, aucun compte n'est ouvert, et une session expirerait de toute façon. Jusqu'ici, toute page et toute donnée de netManager demandaient une connexion.

## Décision
- **Lien à jeton** : un tableau de bord enregistré peut recevoir un jeton aléatoire de 40 caractères (`dashboards.public_token`). L'adresse `/d/{jeton}` l'affiche sans connexion. Le jeton est la seule protection : il se renouvelle (l'ancien lien cesse de fonctionner) et se retire.
- **Administrateurs seulement**, et sur leurs propres tableaux : créer un lien public ouvre une partie des données sans authentification.
- **Lecture seule et périmètre limité** : les routes publiques sont regroupées sous `/d/{jeton}` (`PublicDashboardController`). Elles ne servent que :
  - la page du tableau ;
  - les données de trafic (catalogue, valeurs instantanées, historique, ports d'un équipement) des seuls ports, liaisons et équipements que le tableau affiche (`Dashboard::scope`).
  
  Aucune autre route n'est ouverte : ni action, ni panneau d'équipement. Un clic sur un port affiche son trafic (jauges et historique, `PortHistoryModal` en mode `readonly`), qui reste dans ce périmètre.
- **Clients branchés** (nom, IP) : masqués par défaut, affichés seulement si l'administrateur coche « Afficher les clients » (`dashboards.show_clients`, migration `2026_12_16_000005_add_show_clients_to_dashboards`) ; route `/d/{jeton}/traffic/interfaces/{interface}/attached`, limitée elle aussi au périmètre du tableau.
- **Données personnelles retirées** : le nom de l'utilisateur qui a lancé une tâche n'est pas transmis.
- **Pas de limite de débit** : une première version limitait à 600 requêtes par minute (`throttle`). Avec le cache fichier, le compteur n'est pas atomique : quand plusieurs appels parallèles de la page tombent à son expiration, il est réécrit sans expiration, s'accumule, puis bloque la page (erreur 429 permanente). La protection repose sur le jeton (40 caractères aléatoires) et sur le périmètre limité.

## Conséquences
- Toute personne qui a le lien voit ce que le tableau affiche : noms d'équipements, débits, tâches récentes. Le lien est à traiter comme un mot de passe, et à retirer quand l'écran n'en a plus besoin.
- Un widget ajouté plus tard au tableau élargit d'autant ce que le lien montre.
- Un nouveau widget qui charge ses propres données doit passer par `/traffic/…`, que le client redirige vers les routes du lien (`setPublicToken`, `lib/api.js`). Sinon, il faut ajouter une route publique limitée de la même façon.
