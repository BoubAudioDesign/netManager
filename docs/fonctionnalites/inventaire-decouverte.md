# Inventaire et découverte

Pour les opérateurs. Mis à jour : 2026-12-09.

## Ce que fait la fonction
- **Découverte** depuis le routeur principal : adresses ARP, baux DHCP, voisins MNDP / LLDP, bornes CAPsMAN.
- **Identification** de chaque adresse par SNMP (`sysObjectID`) : le plug-in adapté est choisi automatiquement.
- **Doublons** : un même équipement vu par plusieurs adresses n'apparaît qu'une fois ; seule l'adresse d'administration est gardée.
- **Équipements ignorés** : masquables, restaurables.

## Où
- Menu **Équipements** : liste, bouton **Découvrir**.
- Un équipement découvert mais non géré est « En attente d'adoption » ; **Adopter** le fait passer en gestion.

## Limites
- Un équipement sans SNMP ni plug-in reste en « autre » ; il n'est ni collecté ni modifiable.
- La découverte ne remplace pas la saisie des identifiants : sans identifiant, pas de collecte.

Voir aussi : [Topologie](topologie.md), [Wifi et CAPsMAN](wifi-capsman.md).
