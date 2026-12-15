# Routeur : interfaces, adresses IP, routes et baux DHCP

Pour les administrateurs du réseau et les développeurs. Mis à jour : 2026-12-15.

Pages voisines : [VLAN (L3, DHCP)](vlans.md), [Pare-feu](pare-feu.md), [Trafic](trafic.md).

## Ce que fait la fonction
- **Choix du routeur** : routeur principal par défaut. Une liste apparaît quand plusieurs routeurs sont gérés (rôle `router`), par exemple un routeur isolé.
- **Onglet Interfaces** : interfaces actives, avec leur type, leur état et leur débit. L'interface WAN (celle de la route par défaut) porte un badge.
- **Onglet Adresses IP** : toutes les adresses IPv4 du routeur, avec ces colonnes :
  - adresse et réseau ;
  - interface ;
  - VLAN : quand l'interface est celle d'un VLAN routé par ce routeur, avec un lien vers la page VLAN, où cette adresse se gère ;
  - origine : statique, client DHCP ou dynamique ;
  - commentaire ;
  - état : active, désactivée ou invalide.

  L'adresse par laquelle netManager joint le routeur porte le badge *Accès netManager*. Recherche sur l'adresse, le réseau, l'interface, le commentaire et le VLAN.
- **Onglet Routes** : table de routage, avec ces colonnes :
  - destination (la route par défaut porte un badge) ;
  - passerelle, interface de sortie et distance ;
  - table de routage : colonne et filtre affichés seulement s'il y en a plusieurs ;
  - origine : statique, connectée, DHCP, VPN, OSPF, BGP… ;
  - commentaire ;
  - état : active, inactive ou désactivée.

  Filtres : recherche, table, origine et *Actives uniquement*.
- **Onglet Baux DHCP** : baux de tous les serveurs DHCP du routeur, en sections repliables par serveur. Chaque en-tête de section indique le nom du serveur, son VLAN et son réseau.
  - Colonnes : adresse, MAC, appareil, type (statique ou dynamique, *Bloqué*), état (attribué, en attente…, expiration au survol), vu il y a, commentaire.
  - Appareil : nom déclaré dans l'authentification réseau, sinon alias ou nom d'hôte du client, sinon nom DHCP. Un clic ouvre la fiche du client.
  - Filtres : recherche (adresse, MAC, nom, commentaire), serveur, type.
- **Modifier** (opérateurs) :
  - **Adresses** : *Ajouter une adresse* (adresse avec préfixe, interface, commentaire, active). Un clic sur une ligne la modifie, la corbeille la supprime. Les adresses dynamiques et celles d'un VLAN, gérées depuis la page VLAN, ne sont pas modifiables ici ; l'infobulle de la ligne l'indique.
  - **Routes** : *Ajouter une route* (destination, passerelle IP ou interface, distance, table, commentaire, active). Un clic sur une route statique la modifie, la corbeille la supprime. Les routes connectées, DHCP, VPN… ne sont pas modifiables.
  - **Baux DHCP** :
    - *Ajouter un bail statique* : MAC, adresse, serveur (automatique d'après l'adresse), commentaire, actif.
    - Bail dynamique : *Réserver* (icône signet) le rend statique, à son adresse ou à une autre.
    - Bail statique : clic pour le modifier, corbeille pour le supprimer.
    - Depuis la **fiche d'un client** dont le bail est dynamique, *Réserver cette adresse* ouvre cette fenêtre, pré-remplie, sur le routeur qui porte le bail.
    - Une nouvelle adresse est prise par l'appareil au renouvellement de son bail.
  - Chaque modification est **prévisualisée** (commandes envoyées), puis appliquée. Le routeur est relu à la fin.
- **Relire le routeur** (opérateurs) : lance une collecte immédiate. Sinon, les données suivent la collecte périodique ; la date de la dernière lecture est affichée dans l'en-tête.

## Où
Menu **Routeur**. L'onglet choisi est gardé dans l'adresse de la page (`/router?tab=routes`, `&device=<id>`).

## Ce qui est appliqué sur l'équipement
**Lecture** : le plug-in `mikrotik` lit `/ip/address`, `/ip/dhcp-client`, `/ip/route`, `/ip/dhcp-server` et `/ip/dhcp-server/lease` à chaque collecte (`plugins/mikrotik/routing.py`). L'image lue est gardée dans `devices.facts.ip`, sous la forme `{addresses, routes: {items, total, truncated}, dhcp_servers, leases: {items, total, truncated}}`.

**Écriture** : tâche `apply` avec une opération ponctuelle ([décision 0012](../decisions/0012-adresses-et-routes-routeur-maitre.md)) :

| Opération | Effet sur RouterOS |
|---|---|
| `ip.address.set` | `/ip address add` ou `set` (adresse, interface, commentaire, `disabled`) |
| `ip.address.remove` | `/ip address remove` |
| `route.set` | `/ip route add` ou `set` (`dst-address`, `gateway`, `distance`, `routing-table` en RouterOS 7, `routing-mark` en RouterOS 6, commentaire, `disabled`) |
| `route.remove` | `/ip route remove` |
| `dhcp.lease.set` | `/ip dhcp-server lease add` (`address`, `mac-address`, `server`, commentaire, `disabled`) ou `set` ; bail dynamique : `make-static`, puis `set` |
| `dhcp.lease.remove` | `/ip dhcp-server lease remove` (bail statique seulement) |

Contrôles avant envoi :
- adresse d'hôte valide ;
- interface existante ;
- aucun chevauchement avec le réseau d'une autre interface ;
- pas de doublon ;
- passerelle IP ou interface existante ;
- distance de 1 à 255 ;
- bail : MAC valide, adresse dans le réseau du serveur, hors adresse du routeur, du réseau et de diffusion ; adresse non attribuée à un autre appareil ; un seul bail statique par MAC et par serveur. Un ajout pour une MAC qui a déjà un bail dynamique sur ce serveur réserve ce bail au lieu d'en créer un second.

En cas d'erreur, ce qui a déjà été appliqué est annulé.

**Garde-fous** (confirmation renforcée proposée aussitôt) :
- modification ou suppression de l'adresse par laquelle netManager joint le routeur (un changement de commentaire seul reste libre) ;
- ajout, modification ou suppression d'une route par défaut (`0.0.0.0/0`) ;
- route active qui couvre l'adresse du serveur netManager.

L'adresse d'une interface VLAN reste gérée depuis la page VLAN (opération `vlan.l3`, voir [vlans.md](vlans.md)).

## Limites
- Pas d'état voulu : netManager ne remet pas en place un élément modifié à la main sur le routeur ([décision 0012](../decisions/0012-adresses-et-routes-routeur-maitre.md)).
- Routes : options avancées (`check-gateway`, `pref-src`, `scope`, VRF) conservées mais non modifiables depuis netManager.
- IPv4 seulement.
- MikroTik seulement.
- Au-delà de 1 000 routes ou 2 000 baux, la liste est tronquée et le total est indiqué.
- Bail : options avancées (`address-lists`, `rate-limit`, `lease-time`, `block-access`) conservées mais non modifiables depuis netManager.
- La réservation d'un bail dynamique (`make-static`) n'est pas annulée si l'étape suivante échoue : le bail reste statique à son adresse d'origine.
- Les données datent de la dernière collecte du routeur.

Voir aussi : [Plug-ins](../architecture/plugins.md), [Modèle de données](../architecture/modele-de-donnees.md).
