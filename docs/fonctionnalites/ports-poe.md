# Ports, PoE et configuration de port

Pour les opérateurs. Mis à jour : 2026-12-11.

## Numéro des ports
Partout où un port est affiché (face avant, liste des ports, panneau, voisins, clients, tableau de bord, page Routeur, ports des clients sur la carte), seul son **numéro** est écrit : « 48 » pour GigabitEthernet1/0/48, « 8 » pour ether8-SW-MAIN, « SFP1 » pour sfp-sfpplus1. Le nom complet et la description restent dans l'infobulle, au survol. Sur MikroTik, le numéro vient du nom d'usine du port (`default-name`), qui ne change pas quand on renomme l'interface. Les liaisons entre équipements, sur la carte, gardent les noms complets des ports.

## Vue « face avant »
Chaque switch affiche ses ports : couleur selon l'état et la vitesse (éteint, 100 M, 1 G, 10 G), icône PoE, icône port montant, VLAN au survol. Les cages SFP sont regroupées après les ports cuivre, sous l'intitulé « SFP », et dessinées carrées avec un cadre intérieur (légende « SFP »). Au survol : adresses MAC des appareils branchés (« aucune MAC apprise » si le port est connecté mais n'a rien appris). Un triangle rouge signale une anomalie de liaison.

Dans la liste des ports de la fiche, la colonne *Raccordé à* affiche aussi, sous le nom, l'adresse MAC distante de tout port connecté (nombre de MAC pour un port montant).

## Contrôle de liaison (câble suspect)
Sur chaque port physique connecté, netManager compare les compteurs d'octets reçus et émis sur une fenêtre de 30 secondes, réglable dans **Paramètres → Temps réel** (10 à 3600 s, réglage `link_check_seconds`). La fenêtre se clôt à la première mise à jour des compteurs qui suit son terme : environ 10 s avec le sondage SNMP, sinon à la collecte suivante :
- **Rien reçu** : le switch émet (au minimum les diffusions) mais ne reçoit **rien** de l'appareil branché. Causes probables : câble défectueux (paire de réception coupée), appareil figé, en veille ou bloqué.
- **Rien émis** : l'inverse, plus rare (câble, port bloqué côté switch).

L'anomalie n'est signalée qu'après **deux fenêtres consécutives** (environ 1 minute par défaut) : un appareil peu bavard, comme un téléphone qui ne s'annonce que toutes les 30 à 60 s, n'est pas signalé. Si l'autre sens a trop peu de trafic pour conclure, la fenêtre est prolongée. Seul un sens **strictement à zéro** déclenche l'alerte : un trafic déséquilibré mais présent (téléphone IP, caméra, imprimante) n'est jamais signalé. Il faut aussi au moins 2 Ko dans l'autre sens, pour qu'un port simplement inactif ne soit pas signalé. L'alerte apparaît en badge rouge dans la liste des ports, sur la face avant et dans le panneau du port, avec l'heure du premier constat. Elle disparaît dès que le trafic reprend, ou si le port est déconnecté. Fonctionne avec tous les plug-ins (compteurs relevés à la synchronisation ou par le sondage SNMP). Pas d'alerte « Rien reçu » tant qu'une adresse MAC reste apprise sur le port : l'appareil a émis récemment (un client reste « en ligne » jusqu'à 10 minutes), même s'il est silencieux pendant la fenêtre. Un lien négocié à **10 Mb/s** sans rien recevoir est affiché **« En veille ? »** (orange) : c'est la signature d'un PC en veille avec réveil réseau. Une période trop calme pour conclure pendant 10 fenêtres efface l'alerte.

## Connexion d'un port
Le panneau d'un port connecté liste les appareils branchés : adresse MAC (table MAC du switch, ou voisin LLDP), nom, IP, VLAN, et leur enregistrement dans Authentification réseau (Autorisé, Désactivé, Expiré). Pour une adresse non enregistrée, **Autoriser (RADIUS)** ouvre le formulaire d'Authentification réseau pré-rempli : MAC, nom, emplacement, VLAN actuel. Le VLAN du port est proposé à défaut, sauf sur un port en authentification MAC.

## Configurer un port
Clic sur un port (ou sélection de plusieurs ports, puis **configurer**) :
- **Nom du port** : poussé sur l'équipement et relu à la synchronisation. Sur la plupart des switches, c'est la description du port. Sur **MikroTik**, c'est le **nom de l'interface** (le commentaire n'est plus utilisé) : « SW-MAIN » sur ether8 donne `ether8-SW-MAIN`. Le nom d'usine est gardé en préfixe pour que le port reste reconnaissable dans Winbox. Les espaces deviennent des tirets. Un nom vide rend le nom d'usine. RouterOS reporte le nouveau nom dans sa configuration (bridge, VLAN, pare-feu…), et netManager dans sa base : voisins, clients, règles et zones du pare-feu, historique de trafic. Un renommage fait à la main dans Winbox est suivi de la même façon à la synchronisation suivante.
- **État** : activé / désactivé. Appliqué dès le clic, sans prévisualisation ; une confirmation est demandée pour désactiver (renforcée sur un port montant).
- **Redémarrer le port** : coupé 5 secondes puis rallumé, appliqué tout de suite après confirmation (tâche `port_bounce`). L'état coupé n'est jamais enregistré sur l'équipement. Indisponible sur un port montant : une fois coupé, netManager pourrait ne plus joindre le switch pour le rallumer.
- **Mode** : accès (un VLAN) ou trunk (VLAN taggés + VLAN natif, ou PVID). En trunk, le VLAN natif est non taggé. Sur les Netgear S350, on peut aussi cocher le VLAN natif parmi les VLAN taggés : les trames non taggées reçues vont dans ce VLAN, qui sort taggé, et aucun VLAN ne sort non taggé (configuration courante de certains ports de ces switches, ex. SW-Info g7). Sur les switches Comware (HP 5130), la liste est celle de `port trunk permit vlan`, montrée telle quelle sous « VLAN autorisés », PVID compris s'il y figure. Le PVID autorisé passe non taggé, les autres VLAN taggés. Exemple : `port trunk permit vlan 1 to 2 5 10 to 11 130` avec `port trunk pvid vlan 130` donne les VLAN 1, 2, 5, 10, 11 et 130 cochés et le PVID 130. Un PVID non coché n'est pas autorisé : les trames non taggées sont rejetées, et le panneau le signale. En passant un port d'accès en trunk, son VLAN est coché d'office. Sur les autres équipements, un natif coché en taggé reste non taggé ; le panneau le signale.
- **Authentification MAC** : avec multi-VLAN éventuel (voir [acces-radius](acces-radius.md)).
- **PoE** : mode, priorité, puissance maximale. Cycle d'alimentation pour redémarrer un appareil.
- Une **prévisualisation** montre les commandes avant application ; la configuration est sauvegardée avant. Le réglage **Paramètres → Général → Appliquer sans prévisualisation** supprime cette étape partout : le bouton devient « Appliquer » et la modification part dès le clic. Les garde-fous sont conservés. Le réglage **Ne pas enregistrer automatiquement la configuration** supprime l'enregistrement de démarrage après chaque modification (voir [inventaire-decouverte](inventaire-decouverte.md#ne-pas-enregistrer-automatiquement-la-configuration)).

Lots : pour plusieurs ports, un compteur suit l'avancement et le renommage peut être incrémenté (ex. `Borne 01`, `Borne 02`).

## Cloner un trunk
Dans le panneau d'un port, et dans la modification groupée de plusieurs ports, la liste **Cloner la configuration d'un trunk…** propose les ports trunk de tous les équipements gérés, sauf les routeurs isolés (leurs VLAN sont ceux d'un autre réseau). Ceux de l'équipement en cours sont en tête. Chaque ligne indique le numéro du port, l'équipement raccordé, le VLAN natif et les VLAN taggés. Choisir un trunk passe le port en trunk, avec le même VLAN natif et les mêmes VLAN ; on prévisualise ensuite les commandes, puis on applique comme pour une saisie normale. La liste des VLAN est adaptée à l'équipement cible :
- vers un switch Comware, le VLAN natif est ajouté aux VLAN autorisés (« port trunk permit vlan ») ;
- depuis un switch Comware, il en est retiré.

Un VLAN que netManager ne connaît pas sur l'équipement cible est signalé. Liste servie par `GET /interfaces/trunks` (`InterfaceController::trunks`), composant `TrunkClone`.

## Indicateur « mise à jour en cours »
Un port touché par une tâche en attente ou en cours affiche un sablier (orange). L'affichage se rafraîchit toutes les 2 secondes tant qu'il reste une tâche, puis le résultat apparaît seul. Une modification de port n'attend pas de relecture complète de l'équipement : l'état du port, contrôlé par la vérification, est enregistré directement, et le reste suit par le sondage SNMP.

## Garde-fous
- Port montant ou trunk : l'application demande une confirmation renforcée (`force`), sauf si le port est **déconnecté** au moment de la modification : rien ne peut alors être coupé (`PortOps::fromForm`). L'état connecté est celui que connaît netManager : à jour en quelques secondes avec le sondage SNMP, sinon à la dernière collecte. Une fenêtre de confirmation s'ouvre aussitôt (« … Appliquer quand même ? » ou « Prévisualiser quand même ? ») ; **OK** relance la même modification confirmée. C'est le cas dans le panneau d'un port, la modification groupée et la page Clients (`useJobFlow` avec `forceable`). Si on refuse, la case « Je confirme la modification de ce port montant » reste sous l'erreur. La confirmation est aussi demandée quand c'est le plug-in qui détecte le port montant en lisant l'équipement (trunk, ou voisin LLDP de type switch / routeur branché depuis la dernière collecte), alors que netManager ne le savait pas encore (ex. SW-BLPRADIO branché sur SW-MAIN-2 GigabitEthernet1/0/47).
- Un trunk ne peut pas garder l'authentification MAC (le switch la désactive avant, et la remet si l'annulation le demande).
- Un port passé en accès avec authentification MAC est reconfiguré dans le bon ordre : VLAN d'abord pour l'activation, authentification désactivée d'abord pour le retour en trunk.

## Limites connues
- Un switch peut accepter une commande sans l'appliquer : la relecture détecte ce cas et annule (message « pas appliqué »).
- Le temps d'une application dépend du nombre de sessions ; voir [moteur-et-taches](../architecture/moteur-et-taches.md).

Voir aussi : [VLAN](vlans.md), [Clients](clients.md).
