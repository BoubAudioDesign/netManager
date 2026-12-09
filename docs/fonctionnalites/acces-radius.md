# Accès réseau (VLAN par MAC, RADIUS)

Pour les administrateurs réseau. Mis à jour : 2026-12-09.

## Principe
Chaque appareil autorisé (adresse MAC) reçoit un VLAN attribué par **FreeRADIUS**, à partir d'une base SQL partagée avec netManager. Règle utilisateur : `MAC (ou préfixe OUI) → VLAN`, avec un VLAN par défaut.

## Mise en œuvre
- HP 5130, HP 2510G, RB4011 : authentification MAC sur le port, VLAN renvoyé par RADIUS (`Tunnel-Private-Group-Id`).
- CRS118 : règles MAC → VLAN dans la puce du switch.
- Multi-VLAN : un port hybride peut accueillir plusieurs appareils, chacun dans son VLAN.

## Ce que fait la fonction
- **Endpoints** : appareils déclarés, avec groupe et couleur.
- **Utilisateurs réseau** : comptes d'authentification.
- **Port** : le VLAN actif (attribué) et le VLAN par défaut sont affichés séparément.

## Limites
- Un port d'accès n'accepte qu'un VLAN à la fois, sauf en multi-VLAN.
- L'authentification MAC sur un port montant coupe les équipements situés derrière : confirmation renforcée requise.
- Secret RADIUS : saisi dans le réseau et non dans cette documentation ; voir [securite-et-regles](../conventions/securite-et-regles.md).

Voir aussi : [Ports et PoE](ports-poe.md), [VLAN](vlans.md).
