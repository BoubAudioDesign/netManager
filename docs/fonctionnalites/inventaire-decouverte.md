# Inventaire et découverte

Pour les opérateurs. Mis à jour : 2026-12-10.

## Ce que fait la fonction
- **Découverte** par les voisins (LLDP, MNDP, CDP) : le bouton **Découvrir** (et la découverte périodique, toutes les heures par défaut) collecte le routeur principal, puis tous les switches et routeurs adoptés. Chaque voisin inconnu de type switch, routeur ou borne est créé « En attente d'adoption ». Un équipement n'est donc découvert que s'il envoie du LLDP (ou MNDP / CDP) **et** qu'il est branché sur un équipement adopté. Les baux DHCP et la table ARP alimentent la [liste des clients](clients.md).
- **Équipements réseau parmi les clients** : à chaque découverte, un client vu actif dans les 7 derniers jours, avec une adresse IP, dont l'adresse MAC désigne un constructeur d'équipements réseau (Netgear, MikroTik, HP / H3C) devient une fiche « En attente d'adoption » et quitte la liste des clients. Cela couvre les switches qui n'envoient pas de LLDP, ou branchés derrière un switch non adopté (ex. BAD-8-01, Netgear derrière SW-DMZ). Un équipement qui n'en est pas un se retire avec **Ignorer** : il n'est plus reproposé (le supprimer le ferait revenir à la découverte suivante s'il est encore présent). Un équipement débranché ou décommissionné, lui, peut être supprimé : une entrée ARP périmée du routeur (état `failed`, `stale`) ne compte pas comme une présence et ne le recrée pas.
- **Nom des voisins** : un voisin déjà connu de netManager est toujours affiché sous son nom dans netManager (ex. « MainGW »), jamais sous le nom qu'il annonce en LLDP / MNDP / CDP (« MAIN-GW »). Seul un voisin inconnu garde son nom annoncé, ou son adresse. Le nom est repris à chaque collecte (`sync.py`) et aussitôt après le renommage d'un équipement (`App\Support\NeighborNames`). Quand un port voit plusieurs voisins (MNDP dans tout le segment), le voisin affiché reste le même : seul son nom change.
- **Identification** d'après l'annonce du voisin (nom, description, plate-forme) et, à défaut, le préfixe de l'adresse MAC : plug-in et rôle sont devinés quand c'est possible. Un préfixe HP / H3C désigne un switch, mais le plug-in (ProCurve ou Comware) est à choisir à l'adoption.
- **Netgear S350 (GS308T, GS310TP…)** : ces switches ne publient pas leurs voisins LLDP en SNMP. Le plug-in les lit alors en ligne de commande (`show lldp neighbor`), ce qui demande un compte SSH dans l'identifiant du switch. Ce tableau ne donne pas l'adresse IP du voisin : l'équipement découvert est créé sans adresse, à renseigner avant l'adoption (administrateurs, fiche de l'équipement). SSH est prioritaire : un S350 dont SNMP ne répond pas (switch neuf) est quand même collecté, en ligne de commande seulement ([décision 0015](../decisions/0015-netgear-ssh-prioritaire.md)).
- **Découverte à la connexion d'un port** : quand le sondeur SNMP (ou un trap linkUp) voit un port passer connecté sur un équipement adopté, une collecte de cet équipement est lancée 45 secondes plus tard (le temps que le nouvel appareil s'annonce en LLDP), suivie de la recherche d'équipements réseau parmi les clients. Plusieurs ports connectés à la suite donnent une seule collecte. Le nouvel équipement apparaît donc « En attente d'adoption » environ une minute après son branchement, sans attendre la découverte périodique.
- **Port déconnecté** : le port est vidé aussitôt (sondeur SNMP ou trap linkDown) : ses voisins LLDP / MNDP (et donc les liens de la carte), les équipements vus derrière lui par la table MAC et ses clients filaires (passés hors ligne). Son statut de port montant est gardé jusqu'à la collecte suivante, pour conserver la protection. À la collecte, les clients filaires des ports déconnectés passent aussi hors ligne (équipements sans sondage SNMP).
- **Doublons** : un même équipement vu par plusieurs adresses n'apparaît qu'une fois ; seule l'adresse d'administration est gardée.
- **Équipements ignorés** : masquables, restaurables.
- **Voisins périmés écartés** : un voisin LLDP / CDP / MNDP vu sur un port déconnecté n'est plus affiché ni enregistré (certains switches, comme les Comware, gardent l'annonce d'un appareil débranché). Un appareil annoncé sur plusieurs ports n'est gardé que sur celui où la table MAC le voit : quand il change de prise, l'ancienne disparaît dès que la table MAC du switch l'a oubliée (quelques minutes), à la synchronisation suivante.

## Routeur isolé (NAT)

Un routeur qui fait du NAT vers un réseau distinct (ex. GW-BAD-1) peut être **isolé** : **Équipements → fiche → Modifier → Isoler ce routeur (NAT)**. L'option est proposée pour un routeur qui n'est pas le routeur principal. Sur MikroTik, le formulaire signale les règles de NAT source actives (« NAT détecté (masquerade sur ether1) »), sans isoler automatiquement : le routeur principal fait aussi du NAT vers Internet.

- Le routeur reste géré : interfaces, pare-feu, journal, sondage.
- Ce qui est derrière lui n'est pas intégré : voisins côté réseau local (seuls ceux de l'interface WAN sont gardés), VLAN et couche 3, wifi, clients. La découverte au branchement d'un port ne s'applique pas.
- Pour les autres switches, il compte comme non adopté : les clients vus sur le port qui mène à lui restent rattachés à ce port.
- Il est exclu de la propagation des VLAN et du choix du routeur maître d'un VLAN.
- À l'activation, netManager retire ce qui avait déjà été enregistré, puis relance une collecte :
  - les clients situés par ce routeur ;
  - la couche 3 des VLAN lue sur lui ;
  - les VLAN vus seulement sur lui, sauf le VLAN 1 ;
  - ses voisins.
- Le message de confirmation indique le nombre de clients et de VLAN retirés. Les fiches d'équipements déjà découverts derrière lui restent : à supprimer à la main.
- Badge « isolé » dans la liste des équipements et sur la fiche.

Étape suivante : des zones de routage distinctes, où chaque réseau aura ses propres VLAN, clients et carte ([feuille de route](../suivi/feuille-de-route.md#zones-de-routage-distinctes-étape-future), [décision 0007](../decisions/0007-routeur-isole-avant-zones-de-routage.md)).

## Appliquer sans prévisualisation
Réglage global (**Paramètres → Général**, administrateurs), désactivé par défaut. Une fois activé, toutes les modifications partent dès le clic, pour tous les utilisateurs, sans liste de commandes à valider :
- ports et modification groupée ;
- PoE ;
- VLAN : propagation, et déploiement après validation de tous les équipements ;
- supervision SNMP et réparation de l'authentification MAC ;
- pare-feu : la prévisualisation est confirmée automatiquement.

Le bouton « Prévisualiser » devient « Appliquer ». La copie des règles du pare-feu avant application, l'annulation en cas d'échec et les confirmations des ports montants restent actives.

## Ne pas enregistrer automatiquement la configuration
Réglage global (**Paramètres → Général**), désactivé par défaut. Normalement, après chaque modification, les switches HP (Comware, ProCurve) et Netgear enregistrent leur configuration de démarrage (`save` / `write memory`), l'étape la plus lente d'une application. Avec ce réglage, cet enregistrement n'est plus fait :
- le bouton **Enregistrer la config** de la fiche de l'équipement est mis en avant (en couleur), avec « Configuration non enregistrée » au survol ;
- tant qu'on ne clique pas, les changements sont perdus au redémarrage du switch.

Un enregistrement depuis la fiche remet le bouton à l'état normal. Sans effet sur MikroTik, qui enregistre de lui-même chaque modification.

## Où
- Menu **Équipements** : liste, bouton **Découvrir**.
- Un équipement découvert mais non géré est « En attente d'adoption » ; **Adopter** le fait passer en gestion.
- Fiche d'un équipement : **Synchroniser** (avancement affiché dans la fenêtre de suivi), **Journal en direct** si le plug-in le permet
  (voir [Supervision et journal](supervision-journal.md#journal-en-direct-dun-équipement)).
- **Ajouter à l'inventaire un équipement voisin** (opérateurs) : bouton **Ajouter** dans l'onglet *Voisins* de la fiche, ou **+** dans la liste *Voisins* du panneau latéral, pour un voisin qui n'est pas encore dans netManager. Nom, adresse (à défaut celle relevée dans la liste des clients), type et plug-in sont pré-remplis d'après l'annonce du voisin. Avec un plug-in, la fiche est créée « En attente d'adoption » ; sans plug-in, c'est une simple fiche d'inventaire, visible sur la carte. Un équipement déjà connu (même MAC ou même adresse) est signalé au lieu d'être créé en double.

## Limites
- La découverte à la connexion et le nettoyage immédiat d'un port déconnecté demandent le sondage SNMP de l'équipement (Paramètres → Temps réel). Sans lui, ils n'ont lieu qu'à la collecte suivante.
- Un équipement sans SNMP ni plug-in reste en « autre » ; il n'est ni collecté ni modifiable.
- Un équipement qui n'envoie pas de LLDP / MNDP / CDP, ou branché derrière un switch non adopté (ou adopté sans moyen de lire ses voisins), n'est découvert que si le préfixe de son adresse MAC est celui d'un constructeur connu ; sinon, l'ajouter à la main (**Équipements → Ajouter**) ou depuis l'onglet *Voisins*.
- La découverte ne remplace pas la saisie des identifiants : sans identifiant, pas de collecte.

Voir aussi : [Topologie](topologie.md), [Wifi et CAPsMAN](wifi-capsman.md).
