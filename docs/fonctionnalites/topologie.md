# Topologie

Pour les opérateurs. Mis à jour : 2026-12-14.

## Ce que fait la fonction
Carte interactive : routeur → switches → bornes → clients. Les liens sont déduits des voisins LLDP / MNDP. Un équipement sans aucun lien LLDP (switch muet, ou branché derrière un switch non adopté) est rattaché d'après la table MAC, en **pointillés**, avec la mention « table MAC ». On retient le port qui voit ses adresses MAC avec le moins d'autres équipements derrière lui, donc le plus proche. Si ce port mène par LLDP à un équipement qui ne voit pas lui-même ces adresses (non adopté, non collecté), l'équipement est placé derrière celui-ci. Exemple : BAD-8-01, vu par MainGW sur ether3-DMZ, est relié à SW-DMZ (« vu par MainGW ether3-DMZ ↔ GigabitEthernet4 · table MAC »). Le lien est en trait plein quand il est sûr : le port observateur ne voit que cet équipement et celui-ci voit l'observateur en retour.

Les annonces LLDP / MNDP reçues ou émises par une interface logique (VLAN, bridge) ne créent pas de lien : elles ont traversé les switches et ne disent rien du câblage. Exemple : GW-BAD-1 était relié à SW-WiFi par « vlan130 » alors qu'il est branché sur SW04 - Salle BLP (GigabitEthernet9) ; il est désormais placé par la table MAC. Quand un port voit plusieurs voisins, ceux qui voient ce port en retour l'emportent ; les autres ont été vus à travers eux (ex. GW-BAD-1 vu par SW-2 sur son port montant vers MainGW). Un équipement non adopté, qui n'est pas collecté, n'est pas écarté pour cette raison.

- Positions relatives à l'équipement amont (parent dans l'arbre de la carte, depuis le routeur principal) :
  - équipement racine (routeur principal, groupe non relié) : position absolue ;
  - équipement déplacé à la main : position **figée**, enregistrée comme un décalage par rapport à son amont (`devices.map_parent_id`, `map_x` / `map_y` = décalage) ;
  - autre équipement : placement automatique, même décalage que dans l'arbre.
- Déplacer un équipement entraîne tout ce qui est en aval : équipements figés ou automatiques, clients et nuage Internet. Seule la position de l'équipement déplacé est enregistrée, celles en aval étant relatives.
- **Position auto** (panneau de l'équipement sur la carte) : oublie la position figée (`DELETE /devices/{id}/position`), l'équipement reprend sa place automatique sous son amont.
- « Réorganiser » : disposition automatique ; seules les racines gardent une position, les positions figées sont oubliées.
- Anciennes positions absolues (avant le 14/12) : converties au premier affichage de la carte par un opérateur, sans bouger à l'écran. Une position identique à l'arbre (issue d'une réorganisation) redevient automatique, les autres deviennent figées.
- Un client déplacé à la main garde sa place par rapport à son équipement : décalage mémorisé dans le navigateur (pas sur le serveur) ; « Réorganiser » le remet en automatique.
- Liens borne ↔ borne masqués.
- Piles de switches (stack) regroupées.
- Couleur de l'équipement = couleur de son groupe (voir [groupes-droits](groupes-droits.md)).
- Clic sur un équipement : panneau latéral (ports, clients, voisins, configuration) ; clic sur un client de ce panneau : sa fiche détail.
- Clic sur un client (option « Afficher les clients ») : fiche détail du client (voir [Clients](clients.md#fiche-détail-dun-client)).

## Orientation, charge et liens WAN
- **Orientation** : chaque liaison va de l'amont vers l'aval. L'amont est l'extrémité la plus proche du routeur principal (en nombre de liaisons) ; à égalité, le routeur passe avant le switch, et le switch avant la borne. Toutes les informations sont au centre de la liaison, écrites dans le sens de lecture à l'écran : le port de l'équipement de gauche d'abord, puis celui de droite (ex. SW-Main à gauche, MainGW à droite : « GigabitEthernet1/0/48 ↔ ether8-SW-MAIN »), puis les remarques (« table MAC », « vu par … »). L'ordre est recalculé quand on déplace un équipement. Les noms de ports annoncés en LLDP sous une forme courte (« 48 Interface », « g7 ») sont remplacés à la collecte par le nom de l'interface (`sync.resolve_port`).
- **Charge** : quand le débit est mesuré (sondage SNMP ou collecte de moins de 10 minutes), deux flèches encadrent le libellé, chacune pointant vers l'équipement auquel va le trafic. La deuxième ligne du libellé donne les deux débits dans le même ordre (« ◂ vers la gauche », « vers la droite ▸ ») et, si la vitesse du port est connue, le taux d'utilisation. Couleur de chaque flèche : vert sous 30 %, orange de 30 à 70 %, rouge au-delà ; bleu quand la vitesse du port est inconnue. La mesure est prise sur le port amont, à défaut sur le port de l'équipement aval (sens inversés) ; le port mesuré s'affiche au survol. Un nom de port court annoncé en LLDP (« g7 », « 47 », « 48 Interface ») est rapproché de l'interface (« GigabitEthernet7 », « GigabitEthernet1/0/47 »). Une liaison dont le port mesuré est coupé s'affiche en rouge pointillé, « port coupé » (annonce LLDP pas encore périmée). Les mesures sont relues toutes les 15 secondes, sans redessiner la carte.
- **Liens WAN** : un nuage « Internet » est relié à chaque routeur dont l'interface WAN (route par défaut) ne mène pas déjà à un équipement de la carte. Le lien affiche l'interface (« WAN · ether1-WAN-KNET »), le téléchargement (↓, reçu sur le WAN) et l'envoi (↑). Le lien WAN d'un routeur branché derrière un autre (ex. GW-BAD-1) est sa liaison vers ce réseau, déjà sur la carte. Le nuage suit son routeur quand on le déplace.

## Où
Menu **Topologie**.

## Limites
- Un lien n'apparaît que si l'un des deux équipements le signale (LLDP) ou si une table MAC le permet.
- Les clients derrière un équipement non géré sont affichés « derrière … » : leur port exact est approximatif. Sur la carte, un client vu derrière un port montant qui mène (LLDP) à un switch ou routeur non adopté est rattaché à ce dernier, pas à l'équipement qui l'observe (ex. les machines de SW-DMZ vues par BAD-8-01 sur GigabitEthernet4 ou par MainGW sur ether3-DMZ).

Voir aussi : [Ports et PoE](ports-poe.md), [Clients](clients.md).
