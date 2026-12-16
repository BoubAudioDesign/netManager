# 0012 — Adresses IP et routes : le routeur reste maître

Statut : acceptée. Date : 2026-12-15.

## Contexte
Le pare-feu et le NAT sont gérés par un état voulu enregistré dans la base (`firewall_rules`, `nat_rules`). Ces règles sont repérées sur le routeur par un commentaire `nm#…`. Une synchronisation remet le routeur en conformité avec la base.

Pour les adresses IP et les routes statiques de MainGW, la situation est différente :
- elles sont peu nombreuses (une vingtaine d'adresses, quelques routes statiques) ;
- elles sont déjà en place, créées à la main ;
- une erreur peut couper l'accès au routeur, à Internet ou à netManager.

Un état voulu en base demanderait de reprendre chaque élément, puis de garder la base et le routeur cohérents. Le commentaire, visible par l'administrateur, devrait aussi porter un repère.

## Décision
Pour les adresses IP et les routes, le routeur reste maître, comme pour la couche 3 des VLAN ([0002](0002-etat-voulu-reel.md) s'applique sans table d'état voulu) :
- **Lecture** : l'image lue à chaque collecte est gardée dans `devices.facts.ip`.
- **Écriture** : chaque modification est une opération ponctuelle, prévisualisée puis appliquée :
  - `ip.address.set` et `ip.address.remove` ;
  - `route.set` et `route.remove`.
- **Désignation de l'élément** : son identifiant RouterOS, avec en contrôle l'adresse ou la destination lue (`match`). Si l'identifiant a changé, l'élément est retrouvé par cette valeur ; sinon l'opération est refusée.
- **Pas de repère** dans le commentaire, et pas de reprise à faire : tout élément statique est modifiable.
- **Garde-fous** (confirmation renforcée) : adresse d'accès de netManager au routeur, route par défaut, route qui couvre le serveur netManager. Les éléments dynamiques (client DHCP, PPP, routes connectées) ne sont jamais modifiés.

Le même principe s'applique aux **baux DHCP statiques** (`dhcp.lease.set`, `dhcp.lease.remove`, image dans `facts.ip.leases`), ajoutés le même jour.

Il s'applique aussi aux **liaisons Internet** (`internet.detect.set`, `internet.link.set`, image dans `facts.internet`), ajoutées le 15/12 : membres statiques de la liste WAN et commutateur de la détection automatique de RouterOS.

## Conséquences
- Aucune migration ni table nouvelle. Une modification faite à la main sur le routeur apparaît à la collecte suivante, sans conflit.
- L'annulation en cas d'erreur reste assurée par la tâche : propriétés précédentes, élément supprimé recréé.
- Pas de restauration d'un « état voulu » : netManager ne remet pas une route supprimée à la main. Une sauvegarde de la configuration reste le recours.
- Les adresses des VLAN restent gérées depuis la page VLAN (`vlan.l3`), qui en garde l'image dans `vlans.l3`. La page Routeur ne les modifie pas.
