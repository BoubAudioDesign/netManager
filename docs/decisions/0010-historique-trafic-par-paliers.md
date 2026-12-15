# 0010 — Historique du trafic par paliers dans MariaDB

Statut : acceptée. Date : 2026-12-15.

## Contexte
Le trafic des ports était enregistré une fois par minute, pour les seuls ports physiques, et effacé après 7 jours (`interface_stats`, 1,6 million de lignes). Il fallait aller plus loin :
- un sondage plus fréquent (10 s à 5 min) ;
- un historique long, dont la précision décroît avec l'ancienneté, sans être plus grossier qu'une heure pendant le premier mois ;
- des graphiques zoomables ;
- les liaisons logiques (VLAN, tunnels VPN).

## Décision
- **Stockage dans MariaDB**, sans base de séries temporelles à part (RRDtool, InfluxDB, Prometheus) : pas de service supplémentaire à installer et sauvegarder ([décision 0001](0001-installation-native.md)), et les volumes restent modestes.
- **Points bruts** dans `interface_stats` : un par sondage, pour toute interface connectée, conservés `stats_raw_hours` heures (24 h par défaut).
- **Paliers agrégés** dans une seule table, `interface_stats_rollup`, avec une clé (interface, largeur de tranche, début de tranche) :
  - tranches de 5 min (8 jours : la vue « 7 j » reste en 5 min), 1 h (90 jours) et 1 jour (2 ans) ;
  - pour chaque tranche : moyenne, pic et nombre de points ;
  - début de tranche en secondes Unix, pour ne dépendre du fuseau d'aucune session SQL.
- **Agrégation incrémentale** par le planificateur, chaque minute : chaque palier est recalculé depuis sa dernière tranche, par `INSERT … SELECT … ON DUPLICATE KEY UPDATE`, ce qui la rend idempotente. Chaque palier est alimenté par le précédent.
- **Lecture** : le palier le plus fin qui couvre la période, regroupé en SQL pour ne pas dépasser environ 800 points. Un zoom recharge la fenêtre visible plus finement.

## Conséquences
- Volume maîtrisé : environ 120 Mo de points bruts pour 24 h à 10 s ; le reste est négligeable.
- La moyenne lisse les pointes : le pic de chaque tranche est gardé pour les retrouver.
- Les paliers sont fixes (constantes `stats.TIERS` et `Traffic::TIERS`, à garder identiques). Seule la conservation des points bruts est réglable.
- Un intervalle de sondage plus court augmente le volume brut, pas celui des paliers.
