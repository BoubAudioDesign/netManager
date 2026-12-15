# 15. Glossaire

**Adopter** : prendre en charge un équipement découvert, pour le lire et le modifier.

**Authentification MAC** : un port n'accepte un appareil que si son adresse MAC est reconnue, par RADIUS. L'appareil reçoit alors le VLAN défini pour lui.

**Blocage (drop, reject)** : règle du pare-feu qui refuse un client. *Drop* ignore silencieusement, *reject* renvoie une réponse de refus.

**CAPsMAN** : contrôleur de bornes Wi-Fi intégré à MikroTik. netManager pilote ce contrôleur.

**CDP** : protocole de découverte de voisins, utilisé par certains équipements Cisco. Une des trois annonces reconnues.

**Collecte** : lecture complète d'un équipement (ports, VLAN, clients, voisins). Lancée à la demande ou périodiquement.

**Contrôle de liaison** : détection d'un câble suspect, lorsqu'un port ne reçoit rien (ou n'émet rien) pendant plusieurs fenêtres de 30 secondes.

**Device (RADIUS)** : appareil déclaré dans Authentification réseau, identifié par son adresse MAC.

**DHCP** : service qui attribue automatiquement une adresse IP aux appareils. Un **bail** est l'attribution en cours.

**Drop / Reject** : voir **Blocage**.

**Équipement en attente d'adoption** : équipement découvert, pas encore géré.

**Fenêtre de suivi** : fenêtre en bas de l'écran qui affiche l'avancement d'une tâche.

**Filaire** : client relié par câble à un port d'un switch.

**Firmware** : logiciel interne d'un équipement (Comware pour les HP 5130, RouterOS pour les MikroTik). Sa mise à jour passe par une image ou des paquets, puis un redémarrage.

**IPE** : fichier image de firmware HPE Comware (`.ipe`). Il regroupe les images de démarrage et système, et le switch le décompresse à l'installation.

**FreeRADIUS** : serveur d'authentification réseau utilisé pour l'authentification MAC.

**Groupe** : ensemble d'équipements et d'opérateurs. Un opérateur ne modifie que les équipements de son groupe.

**Isolé (routeur)** : routeur qui fait du NAT vers un autre réseau. Ce qui se trouve derrière lui n'est pas intégré.

**Liste d'adresses** : ensemble d'adresses nommé sur le routeur (`/ip firewall address-list`), utilisé dans les règles de NAT et de pare-feu.

**Liaison (trafic)** : interface suivie dans la page Trafic (accès Internet, tunnel VPN, lien entre switches), avec son nom, son type et sa capacité.

**LLDP** : protocole de découverte de voisins, annoncé par la plupart des switches et routeurs. Il permet de savoir quel port relie quel équipement.

**Masquerade** : NAT source qui fait sortir un réseau local derrière l'adresse de l'interface de sortie du routeur (en général le WAN).

**MNDP** : protocole de découverte de voisins propre à MikroTik.

**NPK** : paquet logiciel RouterOS (`.npk`) : `routeros` (le système) et des paquets complémentaires comme `wireless`. Il est installé au redémarrage suivant.

**NAT** : traduction d'adresses. Un routeur NAT fait passer le trafic d'un réseau privé vers un autre réseau, en changeant les adresses. Voir aussi *Masquerade* et *Redirection de port* ; la page Pare-feu gère le NAT des routeurs MikroTik (onglet *NAT*).

**Native (VLAN natif)** : VLAN auquel sont rattachées les trames non taggées d'un port trunk.

**NMAP** : outil d'analyse réseau. netManager s'en sert en lecture seule pour l'analyse d'un client.

**Ordre personnalisé** : ordre de liste défini à la main par chaque utilisateur, par glisser-déposer.

**Opérateur** : rôle qui peut modifier les équipements de son périmètre.

**PoE (Power over Ethernet)** : alimentation électrique transmise par le câble réseau. Un port PoE alimente, par exemple, une caméra ou une borne.

**Port montant** : port qui relie un switch à un autre équipement géré, ou au routeur. Une modification y demande une confirmation renforcée.

**Prévisualisation** : étape qui montre les commandes qui seront envoyées avant application.

**Plug-in** : pilote qui sait parler à un type d'équipement (MikroTik, Comware, ProCurve, Netgear, SNMP générique).

**PVID** : VLAN attribué aux trames non taggées reçues sur un port.

**Redirection de port** : règle de NAT (`dst-nat`) qui renvoie un port reçu sur le WAN vers une machine interne.

**RouterBOOT** : logiciel de démarrage des cartes MikroTik (RouterBOARD). Il se met à jour à part de RouterOS, puis demande un redémarrage.

**Routeur de bordure** : routeur qui relie le réseau à un autre réseau ou à Internet.

**SNMP** : protocole de lecture des équipements. Utilisé pour le sondage temps réel.

**SSID** : nom d'un réseau Wi-Fi.

**Sablier** : indicateur orange qui signale une tâche en attente ou en cours sur un port ou un équipement.

**Taggé / non taggé** : une trame taggée porte le numéro de son VLAN. Une trame non taggée appartient au VLAN natif du port.

**Trunk** : port qui transporte plusieurs VLAN, taggés, et un VLAN natif.

**Trap** : message envoyé spontanément par un équipement (lien monté, lien coupé).

**TFTP** : protocole simple de transfert de fichiers. Le switch l'utilise pour télécharger une image de firmware depuis netManager, qui n'ouvre son serveur TFTP que le temps du transfert.

**Uptime** : durée depuis le dernier démarrage d'un équipement ou d'un appareil connecté.

**VLAN** : réseau local virtuel. Sépare logiquement le trafic de plusieurs réseaux sur les mêmes câbles.

**WAN** : interface vers Internet ou vers un réseau extérieur.

**Zone (pare-feu)** : regroupement de VLAN et de ports, utilisé par les règles du pare-feu.
