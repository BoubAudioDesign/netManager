# Topologie

Pour les opérateurs. Mis à jour : 2026-12-09.

## Ce que fait la fonction
Carte interactive : routeur → switches → bornes → clients. Les liens sont déduits des voisins LLDP / MNDP, et à défaut de la table MAC (ex. Netgear, sans LLDP).

- Positions des équipements mémorisées ; disposition automatique possible.
- Liens borne ↔ borne masqués.
- Piles de switches (stack) regroupées.
- Couleur de l'équipement = couleur de son groupe (voir [groupes-droits](groupes-droits.md)).
- Clic sur un équipement : panneau latéral (ports, clients, voisins, configuration).

## Où
Menu **Topologie**.

## Limites
- Un lien n'apparaît que si l'un des deux équipements le signale (LLDP) ou si une table MAC le permet.
- Les clients derrière un équipement non géré sont affichés « derrière … » : leur port exact est approximatif.

Voir aussi : [Ports et PoE](ports-poe.md), [Clients](clients.md).
