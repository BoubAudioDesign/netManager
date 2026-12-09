# Ports, PoE et configuration de port

Pour les opérateurs. Mis à jour : 2026-12-09.

## Vue « face avant »
Chaque switch affiche ses ports : couleur selon l'état et la vitesse (éteint, 100 M, 1 G, 10 G), icône PoE, icône port montant, VLAN au survol. Les cages SFP sont regroupées après les ports cuivre.

## Configurer un port
Clic sur un port (ou sélection de plusieurs ports, puis **configurer**) :
- **Nom du port** : poussé sur l'équipement (description) et relu à la synchronisation.
- **État** : activé / désactivé.
- **Mode** : accès (un VLAN) ou trunk (VLAN étiquetés + VLAN natif).
- **Authentification MAC** : avec multi-VLAN éventuel (voir [acces-radius](acces-radius.md)).
- **PoE** : mode, priorité, puissance maximale. Cycle d'alimentation pour redémarrer un appareil.
- Une **prévisualisation** montre les commandes avant application ; la configuration est sauvegardée avant.

Lots : pour plusieurs ports, un compteur suit l'avancement et le renommage peut être incrémenté (ex. `Borne 01`, `Borne 02`).

## Indicateur « mise à jour en cours »
Un port touché par une tâche en attente ou en cours affiche un sablier (orange). L'affichage se rafraîchit toutes les 2 secondes tant qu'il reste une tâche, puis le résultat de la synchronisation apparaît seul.

## Garde-fous
- Port montant ou trunk : l'application demande une confirmation renforcée (`force`).
- Un trunk ne peut pas garder l'authentification MAC (le switch la désactive avant, et la remet si l'annulation le demande).
- Un port passé en accès avec authentification MAC est reconfiguré dans le bon ordre : VLAN d'abord pour l'activation, authentification désactivée d'abord pour le retour en trunk.

## Limites connues
- Un switch peut accepter une commande sans l'appliquer : la relecture détecte ce cas et annule (message « pas appliqué »).
- Le temps d'une application dépend du nombre de sessions ; voir [moteur-et-taches](../architecture/moteur-et-taches.md).

Voir aussi : [VLAN](vlans.md), [Clients](clients.md).
