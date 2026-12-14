# 5. Topologie

La page **Topologie** dessine le réseau sous forme de carte interactive : routeur, switches, bornes, et clients.

> **Capture à faire** : la carte complète, avec le routeur, deux switches, une borne et quelques clients (`images/topologie.png`).

## Lire la carte

- Les **équipements** sont des boîtes, de la couleur de leur groupe (voir chapitre 13).
- Les **liens** relient deux équipements. Ils sont déduits des annonces LLDP et MNDP, et de la table MAC des switches.
- Un lien **plein** est sûr. Un lien **en pointillés**, marqué « table MAC », est déduit d'une table d'adresses : le câblage exact n'est pas confirmé par l'équipement.
- Les **clients** sont affichés autour de leur équipement, si l'option « Afficher les clients » est activée.
- Un nuage **Internet** est relié aux routeurs dont l'interface WAN ne mène pas déjà à un équipement de la carte.

Chaque liaison est orientée de l'amont (le plus proche du routeur principal) vers l'aval. Les informations au centre du lien se lisent dans le sens de l'écran : le port de l'équipement de gauche, puis celui de droite, puis les remarques.

## Charge des liens

Quand le débit est mesuré (sondage SNMP, ou collecte de moins de 10 minutes), deux flèches encadrent le libellé du lien. Chacune pointe vers l'équipement destinataire du trafic.

- **Couleur** : vert sous 30 % d'utilisation, orange de 30 à 70 %, rouge au-delà. Bleu quand la vitesse du port est inconnue.
- La deuxième ligne du libellé donne les deux débits, et le taux d'utilisation si la vitesse est connue.
- Une liaison dont le port mesuré est coupé s'affiche en rouge pointillé, « port coupé ».

Les mesures sont relues toutes les 15 secondes, sans redessiner la carte.

## Liens WAN

Un routeur relié à Internet affiche le lien WAN : interface (par exemple « WAN · ether1-WAN-KNET »), téléchargement (↓) et envoi (↑). Le lien WAN d'un routeur branché derrière un autre (par exemple un routeur isolé) est sa liaison vers ce réseau, déjà sur la carte.

## Déplacer et organiser

- Glissez un équipement pour le placer. Sa position est **figée par rapport à l'équipement dont il dépend** (celui au-dessus de lui dans l'arbre, en direction du routeur). Elle est enregistrée sur le serveur, pour tous les utilisateurs.
- Déplacer un équipement entraîne tout ce qui est branché en aval : switches, bornes, clients, qu'ils aient été placés à la main ou non. Leur disposition autour de l'équipement est conservée.
- Pour annuler la position figée d'un équipement, cliquez dessus, puis **Position auto** dans son panneau : il reprend sa place automatique sous l'équipement dont il dépend. Le bouton n'apparaît que pour un équipement figé.
- **Réorganiser** lance une disposition automatique de toute la carte et oublie toutes les positions figées.
- Un client déplacé à la main garde sa place par rapport à son équipement. Cette position est mémorisée dans le navigateur uniquement.
- Les liaisons entre bornes sont masquées.
- Les piles de switches (stack) sont regroupées.

Le déplacement demande le rôle **opérateur**.

## Panneau latéral

Un clic sur un équipement ouvre un panneau à droite de la carte, avec ses onglets : **Ports**, **Clients**, **Voisins**, **Configuration**. Un clic sur un client de ce panneau ouvre sa fiche détaillée (chapitre 6).

## Pourquoi un lien manque

- Un lien n'apparaît que si l'un des deux équipements le signale (LLDP, MNDP), ou si une table MAC le permet.
- Un équipement qui n'envoie aucune annonce et n'est branché derrière aucun équipement adopté ne peut pas être placé. Adoptez-le, ou ajoutez-le à la main (chapitre 3).
- Un équipement non géré (switch non adopté) peut faire apparaître des clients « derrière » lui, avec un port approximatif.

Voir aussi : [Équipements](03-equipements.md), [Clients](06-clients.md).
