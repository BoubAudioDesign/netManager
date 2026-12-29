# VLAN

Pour les administrateurs réseau. Mis à jour : 2026-12-09. Le routeur MikroTik est le maître des VLAN.

## Ce que fait la fonction
- **Créer et modifier** un VLAN (numéro, nom, couleur).
- **Propager** un VLAN aux équipements de la topologie, de façon sélective : on choisit les ports ou les équipements, et la propagation suit les liens (trunk) entre les équipements.
- **Nommage cohérent** : le même nom sur le routeur et les switches. Le nom est repris de la bonne source à la synchronisation (ex. VLAN 8 = « Vlan domotique », et non le nom d'un service Wi-Fi).
- **Routeur MikroTik (L3)** : interface `vlan<vid>-<nom>`, pool DHCP `nm-vlan<vid>`, serveur `dhcp-vlan<vid>`, options DHCP et DNS.
- **Bridge du VLAN** sur un routeur qui en a plusieurs (ex. `bridge-MAIN` et `bridge-Audio`) : choix *Bridge* dans l'onglet Réseau & DHCP. La liste est lue à la collecte (`facts.bridges`), avec le bridge par défaut en premier. Le choix est passé aux opérations `vlan.l3` et `vlan.propagate` du routeur maître (paramètre `bridge`). Le bridge d'un VLAN dont l'interface existe déjà est affiché sans pouvoir être changé. Sans choix, le plug-in prend le bridge par défaut : parmi les bridges qui filtrent les VLAN, celui qui porte le plus de ports. Auparavant, c'était le premier de la liste, ce qui pouvait placer un nouveau VLAN sur un petit bridge dédié. Une propagation vers des ports qui ne sont pas sur le bridge choisi est refusée.
- **Onglet Baux DHCP** (fiche d'un VLAN dont le serveur DHCP est actif) : baux `bound` des serveurs DHCP de l'interface du VLAN, lus dans `devices.facts.ip` du routeur maître (dernière collecte), via `GET /vlans/{vlan}/leases` (`VlanController::leases`). Chaque bail est complété par le client connu (équipement, port ou SSID, port montant) et le nom de l'appareil (`App\Support\LeaseNames`, partagé avec la page Routeur) ; un clic ouvre la fiche détail du client (panneau par-dessus la fiche VLAN, `Drawer` `stacked`).
- **Zone de pare-feu** : affectation du VLAN à une zone (voir [pare-feu](pare-feu.md)).

## Plan avant application
La page **VLAN** calcule le plan : équipements et ports concernés, commandes par équipement. Rien n'est appliqué tant que vous ne confirmez pas.

## Limites
- Un routeur isolé (NAT, voir [inventaire](inventaire-decouverte.md#routeur-isolé-nat)) n'entre pas dans le plan de propagation et ne peut pas être routeur maître d'un VLAN ; ses VLAN ne sont pas importés.
- Les VLAN connectés directement au routeur n'ont pas besoin de routage supplémentaire.
- Suppression d'un VLAN sur les équipements : non disponible pour l'instant.
- Une modification de VLAN sur un port montant demande une confirmation renforcée (voir [ports-poe](ports-poe.md)).

Voir aussi : [Authentification réseau](acces-radius.md), [Pare-feu](pare-feu.md).
