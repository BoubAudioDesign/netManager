# 11. Routeur

La page **Routeur** présente le routeur principal (MikroTik) : ses interfaces, son état et ses liens.

> **Capture à faire** : la page Routeur, avec la liste des interfaces et leur type (`images/routeur.png`).

## Ce que montre la page

- **Interfaces** : nom, type, état et l'interface WAN (celle de la route par défaut). Le numéro de port est affiché seul ; le nom complet est dans l'infobulle (chapitre 4).

Les ports du routeur se gèrent comme ceux d'un switch (chapitre 4) : renommage, état, redémarrage.

## Routeur isolé

Un routeur qui fait du NAT vers un réseau distinct peut être **isolé** depuis sa fiche (chapitre 3). Il reste visible sur cette page, mais ce qui se trouve derrière lui n'est pas intégré.

## Pare-feu

Les règles du routeur se gèrent dans la page **Pare-feu** (chapitre 10).

## Limites

Les fonctions suivantes du routeur ne sont pas encore disponibles dans netManager : NAT (redirections de ports, masquerade), adresses IP et interfaces VLAN en gestion complète, routes statiques, serveurs DHCP par VLAN et DNS local, QoS. Voir la [feuille de route](../suivi/feuille-de-route.md).

Voir aussi : [Équipements](03-equipements.md), [Pare-feu](10-pare-feu.md), [Topologie](05-topologie.md).
