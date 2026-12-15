# 4. Ports et PoE

Un switch se gère port par port. Cette page décrit la face avant, le panneau d'un port, sa configuration, le PoE et les garde-fous qui protègent le réseau.

## Numéro des ports

Partout où un port est affiché, seul son **numéro** est écrit : « 48 » pour GigabitEthernet1/0/48, « 8 » pour ether8-SW-MAIN, « SFP1 » pour sfp-sfpplus1. Le nom complet et la description restent visibles dans l'infobulle, au survol.

Sur MikroTik, le numéro vient du nom d'usine du port, qui ne change pas quand on renomme l'interface.

## La face avant

Chaque switch affiche une représentation de ses ports :

- **Couleur** selon l'état et la vitesse : éteint, 100 Mb/s, 1 Gb/s, 10 Gb/s.
- **Bordure à la couleur du VLAN** auquel le port est raccordé (couleur choisie sur la page VLAN ; un VLAN sans couleur ne colore pas la bordure). Pour un port en authentification MAC, c'est le VLAN attribué à l'appareil branché, sinon le VLAN par défaut du port. Un port montant ou un trunk n'est pas coloré, car il transporte plusieurs VLAN. Un port désactivé garde sa bordure en pointillés. Le numéro et le nom du VLAN figurent dans l'infobulle. Même chose dans le widget *Switch : charge des ports* du tableau de bord.
- **Icône PoE** pour les ports qui alimentent un appareil.
- **Icône de port montant** pour les ports qui relient un autre équipement géré (voir plus bas).
- **Triangle rouge** : anomalie de liaison (voir « Contrôle de liaison »).
- Les cages SFP sont regroupées après les ports cuivre, sous l'intitulé « SFP ». Elles sont carrées, avec un cadre intérieur.
- Au survol, les adresses MAC des appareils branchés s'affichent (« aucune MAC apprise » si le port est connecté mais n'a rien appris).

> **Capture à faire** : la face avant d'un switch avec des ports éteints, connectés, PoE et un port montant (`images/face-avant.png`).

## Le panneau d'un port

Un clic sur un port ouvre son panneau latéral :

- l'état (connecté, déconnecté), la vitesse et le nom du port ;
- le mode (accès ou trunk), le VLAN natif et les VLAN taggés ou autorisés ;
- l'authentification MAC, si elle est active ;
- le PoE, si le port le gère ;
- le **trafic** : deux jauges (reçu, émis) rapportées à la vitesse du port et mises à jour toutes les 5 secondes, et le bouton **Historique** qui affiche le graphique du débit (période et zoom au choix, chapitre 16) ;
- la liste des appareils branchés : adresse MAC, nom, IP, VLAN, et leur enregistrement dans Authentification réseau (**Autorisé**, **Désactivé**, **Expiré**).

Pour une adresse non enregistrée, le bouton **Autoriser (RADIUS)** ouvre le formulaire d'Authentification réseau, déjà rempli avec l'adresse MAC, le nom, l'emplacement et le VLAN actuel.

![Panneau d'un port trunk : état, VLAN natif, VLAN taggés, PoE](images/panneau-port.png)

*Figure 1 — Panneau du port GigabitEthernet1/0/2 d'un switch : mode trunk, VLAN natif et taggés, bouton Prévisualiser.*

> **Capture à faire** : le panneau d'un port d'accès connecté, avec un appareil enregistré dans Authentification réseau (`images/panneau-port-acces.png`).

Dans la liste des ports d'une fiche d'équipement, la colonne **Raccordé à** indique la MAC distante de chaque port connecté (ou le nombre de MAC pour un port montant).

## Configurer un port

Cliquez sur un port, ou sélectionnez plusieurs ports puis **Configurer** pour une modification groupée.

| Réglage | Effet |
|---|---|
| **Nom du port** | Poussé sur l'équipement, puis relu à la synchronisation. Sur la plupart des switches, c'est la description du port. Sur **MikroTik**, c'est le nom de l'interface : « SW-MAIN » sur ether8 donne `ether8-SW-MAIN`. Le nom d'usine reste en préfixe pour que le port reste reconnaissable dans Winbox. Un nom vide rétablit le nom d'usine. |
| **État** | Activé ou désactivé. Désactiver demande une confirmation (renforcée sur un port montant). |
| **Redémarrer le port** | Coupe le port 5 secondes, puis le rallume, après confirmation. Indisponible sur un port montant : une fois coupé, netManager pourrait ne plus joindre le switch pour le rallumer. |
| **Mode** | **Accès** (un seul VLAN) ou **Trunk** (VLAN taggés et VLAN natif). |
| **Authentification MAC** | Voir le chapitre 9. |
| **PoE** | Mode, priorité et puissance maximale. **Cycle d'alimentation** pour redémarrer l'appareil alimenté. |

### Mode trunk et VLAN

En trunk, le VLAN natif sort non taggé, les autres VLAN sortent taggés. Quelques cas particuliers :

- **Netgear S350** : le VLAN natif peut aussi être coché parmi les VLAN taggés. Les trames non taggées reçues vont dans ce VLAN, qui sort taggé.
- **Comware (HP 5130)** : la liste affichée est celle de `port trunk permit vlan`. Le PVID autorisé passe non taggé, les autres VLAN taggés. Un PVID non coché n'est pas autorisé : les trames non taggées sont rejetées, et le panneau le signale.
- En passant un port d'accès en trunk, son VLAN est coché d'office.

### Prévisualisation

Par défaut, une modification affiche d'abord les commandes qui seront envoyées (**Prévisualiser**), puis vous confirmez (**Appliquer**). Le réglage **Appliquer sans prévisualisation** (chapitre 13) supprime cette étape : le bouton devient **Appliquer**, et la modification part dès le clic. Les garde-fous restent actifs.

### Lots de ports

Pour plusieurs ports à la fois, un compteur suit l'avancement. Le renommage peut être incrémenté pour numéroter des équipements (par exemple `Borne 01`, `Borne 02`).

## Cloner un trunk

Dans le panneau d'un port, et dans la modification groupée, la liste **Cloner la configuration d'un trunk…** propose les ports trunk de tous les équipements gérés. Les ports de l'équipement en cours sont en tête. Chaque ligne indique le numéro du port, l'équipement raccordé, le VLAN natif et les VLAN taggés.

Choisir un trunk passe le port en trunk avec le même VLAN natif et les mêmes VLAN. Vous prévisualisez ensuite les commandes, puis vous appliquez comme pour une saisie normale.

Les routeurs isolés ne sont pas proposés, car leurs VLAN appartiennent à un autre réseau.

Un VLAN que netManager ne connaît pas sur l'équipement cible est signalé avant application.

## Garde-fous

### Port montant et trunk

Un **port montant** relie un switch à un autre équipement géré (ou au routeur). Un **trunk** transporte plusieurs VLAN. Les modifier peut couper l'accès à tout ce qui se trouve derrière.

Dans ce cas, une fenêtre de confirmation s'ouvre : « … Appliquer quand même ? » ou « Prévisualiser quand même ? ». **OK** relance la même modification, confirmée. Si vous refusez, la case « Je confirme la modification de ce port montant » reste visible sous l'erreur.

Ce garde-fou ne s'applique pas à un port **déconnecté** : rien n'est alors coupé.

La confirmation est aussi demandée quand le plug-in découvre, à la lecture de l'équipement, qu'un port est un port montant (trunk, ou voisin LLDP de type switch ou routeur branché depuis la dernière collecte), alors que netManager ne le savait pas encore.

### Authentification MAC et trunk

Un trunk ne peut pas garder l'authentification MAC : le switch la désactive avant, et la rétablit si l'annulation le demande. Un port repassé en accès avec authentification MAC est reconfiguré dans le bon ordre : VLAN d'abord pour l'activation, authentification désactivée d'abord pour le retour en trunk.

### Application refusée ou sans effet

Un switch peut accepter une commande sans l'appliquer. netManager relit alors l'équipement et annule : le message indique « pas appliqué ».

## Contrôle de liaison (câble suspect)

Sur chaque port physique connecté, netManager compare les compteurs d'octets reçus et émis sur une fenêtre de 30 secondes (réglable dans **Paramètres → Temps réel**, de 10 à 3600 secondes).

- **Rien reçu** : le switch émet, mais ne reçoit rien de l'appareil branché. Causes probables : câble défectueux, appareil figé, en veille ou bloqué.
- **Rien émis** : l'inverse, plus rare.

L'alerte n'est signalée qu'après deux fenêtres consécutives. Un trafic déséquilibré mais présent (téléphone IP, caméra) n'est jamais signalé. Un port qui n'a presque rien échangé n'est pas signalé non plus.

L'alerte apparaît en badge rouge dans la liste des ports, sur la face avant et dans le panneau du port, avec l'heure du premier constat. Elle disparaît dès que le trafic reprend, ou si le port est déconnecté.

Un lien négocié à **10 Mb/s** sans rien recevoir est affiché **« En veille ? »** (orange) : c'est souvent un PC en veille avec réveil réseau.

## Indicateur « mise à jour en cours »

Un port touché par une tâche en attente ou en cours affiche un **sablier orange**. Il se rafraîchit toutes les 2 secondes tant qu'une tâche tourne, puis le résultat apparaît seul.

Une modification de port n'attend pas la relecture complète de l'équipement : son état est vérifié, puis enregistré directement.

Voir aussi : [Équipements](03-equipements.md), [VLAN](07-vlan.md), [Clients](06-clients.md).
