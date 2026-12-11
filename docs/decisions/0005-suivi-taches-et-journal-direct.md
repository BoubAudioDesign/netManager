# 0005 — Suivi des tâches en direct et journal des équipements en temps réel

Statut : acceptée. Date : 2026-12-10.

## Contexte
Une synchronisation, une application ou une analyse peut durer de quelques secondes à plusieurs minutes. Jusqu'ici, l'interface n'affichait qu'un bouton en attente puis un message final : impossible de savoir ce que fait le moteur ni où il en est. Par ailleurs, l'opérateur doit pouvoir lire le journal d'un équipement (log RouterOS…) sans ouvrir Winbox ou une session SSH.

## Décision
- **Avancement des tâches** : le SDK fournit `progress` (`step`, `info`, `detail`, `warn`, `error`). Le worker installe, pour le fil d'exécution de la tâche, un rapporteur qui écrit chaque message dans `net_job_events`, sur une connexion à la base séparée. Le moteur, le SDK (changements, vérification, transports) et les plug-ins l'appellent sans connaître la tâche. Seules les tâches lancées depuis l'interface (`user_id`) sont suivies ; purge après 2 jours.
- **Fenêtre de suivi** : `pollJob` (interface) lit les événements avec la tâche (`GET /jobs/{id}?after=`) et ouvre la fenêtre de suivi si la tâche dure plus de 1,5 s : vue synthétique (étapes) ou détaillée (lectures, commandes). Toute action longue passe par `pollJob` : la règle s'applique d'office aux nouvelles actions.
- **Journal en temps réel** : nouvelle capacité de plug-in `log` (`read_log(cursor, limit)`). Lecture par l'API interne du moteur, qui garde une connexion ouverte par équipement entre deux lectures (60 s sans lecture : fermeture), et non par une tâche : pas de ligne `net_jobs` toutes les 2 s, pas d'attente derrière une autre tâche du même équipement. Laravel relaie (`/devices/{device}/log/feed`, opérateurs) ; la page s'ouvre dans une fenêtre à part.

## Conséquences
- Une tâche suivie écrit quelques dizaines à quelques centaines de lignes (3000 au plus).
- Le journal en direct ouvre une connexion d'administration supplémentaire sur l'équipement tant que la fenêtre est ouverte.
- Tout nouveau plug-in déclare `log` s'il sait lire le journal de l'équipement ; toute nouvelle tâche annonce ses étapes.

Voir [moteur et tâches](../architecture/moteur-et-taches.md), [plug-ins](../architecture/plugins.md).
