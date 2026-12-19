# Routeur : interfaces, liaisons Internet, adresses IP, routes et baux DHCP

Pour les administrateurs du réseau et les développeurs. Mis à jour : 2026-12-19.

Pages voisines : [Bande passante](bande-passante.md), [VLAN (L3, DHCP)](vlans.md), [Pare-feu](pare-feu.md), [Trafic](trafic.md).

## Ce que fait la fonction
- **Choix du routeur** : routeur principal par défaut. Une liste apparaît quand plusieurs routeurs sont gérés (rôle `router`), par exemple un routeur isolé.
- **Onglet Interfaces** : interfaces actives, avec leur type, leur état et leur débit. L'interface de la route par défaut porte le badge *WAN*.
- **Liaisons Internet** (en tête de l'onglet Interfaces) : interfaces membres de la liste WAN du routeur, celle qu'utilisent le masquage NAT (`out-interface-list=WAN`) et les règles d'usine du pare-feu.
  - Mode **manuel** (badge bleu *Manuel*, pastille « globe M ») : membre statique, ajouté par un administrateur.
  - Mode **automatique** (badge orange *Auto*, pastille « globe A ») : membre dynamique, ajouté par la détection Internet de RouterOS.
  - Colonne *Internet* : mode de la liaison ; sinon, classement de la détection (Internet joignable, classée WAN, classée LAN, pas de lien…). L'infobulle donne l'état et le temps de réponse mesuré par RouterOS.
  - Une liaison Internet sans lien reste affichée (liaison de secours débranchée, par exemple).
  - Commutateur **Détection automatique** : active ou désactive la détection RouterOS (`/interface detect-internet`, RouterOS 6.44 et plus). À l'activation, on choisit les interfaces examinées : toutes (`all`) ou une liste d'interfaces du routeur. Un triangle orange signale une détection active sur toutes les interfaces.
- **Face avant des ports** (fiche et panneau du routeur) : une pastille « globe A » ou « globe M » marque les ports qui sont des liaisons Internet ; l'infobulle du port donne le mode et l'état.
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
  - **Liaisons Internet** : icône globe d'une interface pour en faire une liaison Internet manuelle, corbeille pour la retirer. Une liaison automatique ne se retire pas à la main : désactiver la détection ou limiter les interfaces examinées.
  - **Adresses** : *Ajouter une adresse* (adresse avec préfixe, interface, commentaire, active). Un clic sur une ligne la modifie, la corbeille la supprime. Les adresses dynamiques et celles d'un VLAN, gérées depuis la page VLAN, ne sont pas modifiables ici ; l'infobulle de la ligne l'indique.
  - **Routes** : *Ajouter une route* (destination, passerelle IP ou interface, distance, table, commentaire, active). Un clic sur une route statique la modifie, la corbeille la supprime. Les routes connectées, DHCP, VPN… ne sont pas modifiables.
  - **Baux DHCP** :
    - *Ajouter un bail statique* : MAC, adresse, serveur (automatique d'après l'adresse), commentaire, actif.
    - Bail dynamique : *Réserver* (icône signet) le rend statique, à son adresse ou à une autre.
    - Bail statique : clic pour le modifier, corbeille pour le supprimer.
    - Depuis la **fiche d'un client** dont le bail est dynamique, *Réserver cette adresse* ouvre cette fenêtre, pré-remplie, sur le routeur qui porte le bail.
    - Une nouvelle adresse est prise par l'appareil au renouvellement de son bail.
  - Chaque modification est **prévisualisée** (commandes envoyées), puis appliquée. Le routeur est relu à la fin.
- **Onglet Bande passante** : limites et priorités par client, groupe, VLAN ou interface. Voir [bande-passante.md](bande-passante.md).
- **Sauvegarde préalable** : avant chaque modification du routeur (liaisons, adresses, routes, baux, bande passante), un export complet de la configuration est enregistré ; si l'export échoue, rien n'est modifié.
- **Relire le routeur** (opérateurs) : lance une collecte immédiate. Sinon, les données suivent la collecte périodique ; la date de la dernière lecture est affichée dans l'en-tête.

## Où
Menu **Routeur**. L'onglet choisi est gardé dans l'adresse de la page (`/router?tab=routes`, `&device=<id>`).

## Ce qui est appliqué sur l'équipement
**Lecture** : le plug-in `mikrotik` lit `/ip/address`, `/ip/dhcp-client`, `/ip/route`, `/ip/dhcp-server` et `/ip/dhcp-server/lease` à chaque collecte (`plugins/mikrotik/routing.py`). L'image lue est gardée dans `devices.facts.ip`, sous la forme `{addresses, routes: {items, total, truncated}, dhcp_servers, leases: {items, total, truncated}}`.

Liaisons Internet (`plugins/mikrotik/internet.py`) : `/interface/detect-internet`, son état (`/state`), `/interface/list` et `/interface/list/member`. Image dans `devices.facts.internet` : `{supported, detect: {enabled, detect_list, wan_list, internet_list, lan_list}, list, links: [{interface, mode, manual, auto, lists, state, rtt}], states, interface_lists}`. La liste des liaisons est celle de la détection (`wan-interface-list`), sinon `WAN`. `App\Support\InternetLinks` en tire, pour chaque interface, le champ `internet` des pages Routeur et équipement.

**Écriture** : tâche `apply` avec une opération ponctuelle ([décision 0012](../decisions/0012-adresses-et-routes-routeur-maitre.md)) :

| Opération | Effet sur RouterOS |
|---|---|
| `ip.address.set` | `/ip address add` ou `set` (adresse, interface, commentaire, `disabled`) |
| `ip.address.remove` | `/ip address remove` |
| `route.set` | `/ip route add` ou `set` (`dst-address`, `gateway`, `distance`, `routing-table` en RouterOS 7, `routing-mark` en RouterOS 6, commentaire, `disabled`) |
| `route.remove` | `/ip route remove` |
| `dhcp.lease.set` | `/ip dhcp-server lease add` (`address`, `mac-address`, `server`, commentaire, `disabled`) ou `set` ; bail dynamique : `make-static`, puis `set` |
| `dhcp.lease.remove` | `/ip dhcp-server lease remove` (bail statique seulement) |
| `internet.detect.set` | `/interface detect-internet set detect-interface-list=<liste>` ou `none` ; à l'activation, `wan-interface-list` et `internet-interface-list` vides passent à `WAN` (liste créée si absente) |
| `internet.link.set` | `/interface list member add list=WAN interface=<interface>` (commentaire « Liaison Internet (netManager) ») ou `remove` du membre statique ; un membre statique désactivé est réactivé (`disabled=no`) |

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
- route active qui couvre l'adresse du serveur netManager ;
- détection Internet activée sur toutes les interfaces (`all`) : une interface interne classée `wan` entre dans la liste WAN, et la règle d'usine « drop all from WAN not DSTNATed » coupe l'accès à Internet de ses clients (cas rencontré sur GW-BAD-1 le 15/12, voir [dépannage](../exploitation/depannage.md)) ;
- liaison Internet ajoutée sur une interface interne (serveur DHCP) ou sur l'interface par laquelle netManager joint le routeur ;
- liaison Internet retirée de l'interface de la route par défaut (le masquage NAT ne s'y appliquerait plus).

L'adresse d'une interface VLAN reste gérée depuis la page VLAN (opération `vlan.l3`, voir [vlans.md](vlans.md)).

## Limites
- Pas d'état voulu : netManager ne remet pas en place un élément modifié à la main sur le routeur ([décision 0012](../decisions/0012-adresses-et-routes-routeur-maitre.md)).
- Routes : options avancées (`check-gateway`, `pref-src`, `scope`, VRF) conservées mais non modifiables depuis netManager.
- IPv4 seulement.
- MikroTik seulement.
- Liaisons Internet : une seule liste (celle de la détection, sinon `WAN`) ; la détection RouterOS n'existe pas avant la version 6.44.
- Au-delà de 1 000 routes ou 2 000 baux, la liste est tronquée et le total est indiqué.
- Bail : options avancées (`address-lists`, `rate-limit`, `lease-time`, `block-access`) conservées mais non modifiables depuis netManager.
- La réservation d'un bail dynamique (`make-static`) n'est pas annulée si l'étape suivante échoue : le bail reste statique à son adresse d'origine.
- Les données datent de la dernière collecte du routeur.

Voir aussi : [Plug-ins](../architecture/plugins.md), [Modèle de données](../architecture/modele-de-donnees.md).
