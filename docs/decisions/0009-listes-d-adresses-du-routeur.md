# 0009 — Listes d'adresses du routeur à la place des groupes d'adresses

Statut : acceptée. Date : 2026-12-15.

## Contexte
Le pare-feu avait des **groupes d'adresses** netManager : partagés par tous les routeurs, recopiés sur chaque routeur qui les utilisait sous un nom technique (`nm-g<id>`). Le NAT a ensuite apporté les **listes d'adresses du routeur** : propres à un routeur, sous leur vrai nom, avec la reprise des listes existantes (ex. `ProxmoxSRV` sur MainGW).

Les deux répondaient au même besoin : nommer un ensemble d'adresses pour l'utiliser comme source ou destination d'une règle. Deux notions voisines dans la même page prêtaient à confusion. Aucun groupe n'avait été créé.

## Décision
- Seules restent les **listes d'adresses du routeur** (table `address_lists`), utilisables dans les règles de NAT et de filtrage (`src_type` / `dst_type` = `list`).
- Les groupes d'adresses sont supprimés : table `firewall_address_groups`, modèle, routes, onglet. La migration `2026_12_15_000003_merge_address_groups_into_lists` convertit un groupe utilisé par une règle en liste gérée du routeur de cette règle.
- Les entrées `nm-g<id>` restées sur un routeur sont retirées à la prochaine application du pare-feu.
- L'onglet *Groupes* devient *Services* (groupes de ports, toujours partagés entre routeurs).

## Conséquences
- Une liste appartient à un routeur : pour la même liste sur deux routeurs, il faut la créer sur chacun. Acceptable avec deux routeurs ; une copie d'un routeur à l'autre pourra être ajoutée si le besoin apparaît.
- Une liste existante sur le routeur se reprend sans modification, ce que les groupes ne permettaient pas.
- Les noms `nm-…` restent réservés à netManager.
