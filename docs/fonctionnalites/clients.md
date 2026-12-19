# Clients

Pour les opérateurs. Mis à jour : 2026-12-10 (analyse nmap, bail DHCP, liste par groupe).

## Ce que fait la fonction
Liste de tous les appareils vus sur le réseau, filaires et Wi-Fi, avec leur adresse IP, leur MAC, leur port ou leur SSID, leur VLAN, le signal et le débit.

- **Présentation** (comme la page Authentification réseau) : onglets Tous / Wifi / Filaires, recherche, filtre « En ligne uniquement » et filtre par groupe. Sans filtre de groupe, la liste est découpée en sections : un groupe par section (ordre alphabétique), puis « Sans groupe » (déclarés sans groupe) et « Non déclarés » ; les clients sont triés par nom dans chaque section, ou selon la colonne de tri choisie. Chaque section se replie d’un clic sur son en-tête (Alt + clic : toutes) ; l’état est mémorisé dans le navigateur et tout se déplie pendant une recherche.
- **Groupe** : si l'appareil est déclaré dans *Authentification réseau*, son nom et la couleur de son groupe apparaissent (liseré coloré).
- **Signal et débit** : pour un client wifi, signal (dBm) et débit de la liaison radio. Pour un client filaire branché sur un port d'accès d'un équipement géré, ces colonnes montrent le trafic **mesuré sur le port du switch** :
  - colonne *Signal* : mini-graphique de la dernière heure (moyennes par tranches de 2 min, points bruts de `interface_stats`) ; vert : reçu par le client (sortant du port), bleu : envoyé (entrant), mêmes couleurs que l'historique du port ;
  - colonne *Débit* : débit actuel ↓ reçu et ↑ envoyé (`interfaces.tx_bps` / `rx_bps` du port, vus du client) ;
  - un clic sur le graphique ouvre l'historique complet du port ; l'infobulle signale un port partagé avec d'autres clients (téléphone IP + PC) ;
  - pas de mesure pour un client vu derrière un port montant (le port est partagé) ni pour un client hors ligne.
- **Hors ligne** : un client disparaît de la liste des clients en ligne après 10 minutes sans signal, puis il est purgé automatiquement. Il faut aussi que l'équipement qui le voyait ait été relu depuis sans le revoir. Pour un client wifi rattaché à une borne CAPsMAN, c'est la relecture du **contrôleur** qui compte : seule sa table d'enregistrement voit les clients wifi, la collecte directe de la borne ne les voit pas.
- **Adresse IP** : quand le routeur connaît plusieurs adresses pour un même appareil (changé de VLAN, entrée ARP périmée de l'ancien), l'ordre est : entrée ARP active, puis bail DHCP actif, puis entrée ARP périmée ; à rang égal, l'adresse du sous-réseau du VLAN où le client est vu. Une adresse non prouvée hors de ce sous-réseau n'est pas retenue. Une adresse affichée qui reste hors du sous-réseau du VLAN est signalée en orange (⚠), dans la liste et sur la fiche. Le VLAN 1 (par défaut, non taggé) n'est pas contrôlé : il ne correspond pas au même réseau d'un site à l'autre. Ex. Signage-1, passé du VLAN 10 au VLAN 2 : 192.168.2.17 et non plus 192.168.0.21.
- **Switch sans VLAN** : un switch sans aucun port trunk (aucun VLAN taggé sur ses ports) ne peut transporter vers l'amont qu'un seul VLAN, celui du port en amont. Les VLAN déclarés sur le switch et le PVID de ses ports d'accès ne comptent pas. Un client vu en VLAN 1 (trame non taggée) reçoit le VLAN natif de ce port amont ; un client vu avec un autre VLAN (trame taggée qui traverse le switch, ex. bornes wifi multi-SSID derrière SW-WiFi) garde ce VLAN. Ses clients sont rattachés à ce VLAN, pas au VLAN 1. Le port amont est le port d'un autre équipement adopté qui le voit (voisin LLDP ou table MAC), le plus proche, hors ports tournés vers le routeur principal. Ex. BAD-8-01, derrière SW-DMZ sur MainGW ether3-DMZ (accès VLAN 130) : clients en VLAN 130. La fiche du switch affiche le badge « Sans trunk · VLAN 130 (amont) », ou « VLAN n natif (amont) » quand le port amont est un trunk.
- **Derrière …** : pour un client vu derrière un port montant, le nom affiché est celui de l'inventaire (ex. SW-DMZ), à défaut le nom annoncé en LLDP.
- **Port en authentification MAC** : chaque adresse MAC vue sur le port est un client branché à cet endroit, même si le port est vu comme montant (téléphone IP annoncé en LLDP, petit switch). Exception : un port qui mène à un équipement adopté reste un port montant, et ses clients sont situés par cet équipement. Cela concerne par exemple un CRS1xx en RouterOS 7 dont tous les ports, port montant compris, ont le VLAN par adresse MAC activé.
- **Jamais vu** : une adresse connue seulement par un bail DHCP ou une entrée ARP périmée du routeur est notée (adresse IP, nom), sans date « vu le » ; elle est purgée après la même durée, comptée depuis sa première apparition.
- **Dans la carte** : clic sur un switch → tous les clients découverts, avec le port quand il est connu.

## Fiche détail d'un client
Un clic sur un client ouvre sa fiche, partout où il apparaît : page Clients (clic sur la ligne), carte (clients affichés), panneau d'un switch, onglet *Clients* et colonne des clients des ports d'un équipement, page Authentification réseau (bouton ⓘ, MAC du journal RADIUS), règle de blocage du pare-feu.

La fiche réunit :
- **Identité** : IP, MAC, **fabricant** (préfixe MAC, base IEEE du serveur) ou « MAC aléatoire (privée) » ;
- **Type d'appareil** (téléphone, ordinateur, imprimante, téléphone IP…), déduit de l'analyse ;
- **Connexion** : en ligne ou non, équipement, port ou SSID, VLAN, signal, débits, **connecté depuis** (Wi-Fi), **uptime** (SNMP, ou estimé par nmap), distance en sauts, première apparition, dernière vue ;
- **Bail DHCP** relevé sur le routeur : statique ou dynamique, serveur, expiration, **classe annoncée** par le client (option 60 : « MSFT 5.0 » = Windows, « android-dhcp-13 » = Android 13, « dhcpcd…Linux… » = Linux et sa carte…), identifiant client. Un appareil changé de VLAN garde son ancien bail « bound » jusqu'à l'échéance : la fiche montre le bail de l'adresse retenue (`sync.lease_for`). Bail dynamique : lien **Réserver cette adresse** (opérateurs), vers l'onglet *Baux DHCP* de la page [Routeur](routeur.md) ;
- **Port d'accès** (filaire) : état, vitesse, PoE, mode VLAN, authentification MAC ;
- **Authentification réseau** : device déclaré ou non, groupe, utilisateur, état, 5 dernières authentifications RADIUS ; enregistrement et vérification depuis la fiche (voir ci-dessous) ;
- **Blocages pare-feu**, avec lien vers les règles ;
- **Analyse réseau** (opérateurs) : bouton **Analyser**. Quelques secondes pour un client ouvert, 2 à 3 minutes pour un client protégé par un pare-feu. Le serveur interroge le device en **lecture seule** :
  - ping (latence, TTL) et nom DNS inverse ;
  - **nmap** : les 1000 ports TCP les plus courants et 11 ports UDP (DNS, DHCP, NTP, NetBIOS, SNMP, UPnP, mDNS, SIP…), versions des services, **empreinte du système** (jusqu'à 3 candidats avec leur précision), **uptime estimé** et distance ;
  - scripts nmap de lecture seule : titre et serveur web, certificat HTTPS, découverte Windows (SMB : version exacte et nom de l'ordinateur ; RDP : nom et version), NetBIOS, SNMP, UPnP, services mDNS annoncés, NTP, imprimantes CUPS, AFP, VNC, RTSP, SIP ; affichés sous chaque port et dans « Informations du système » ;
  - sondes propres à netManager : bannières (SSH, FTP…), noms NetBIOS, mDNS et modèle annoncé (Apple…), description UPnP (TV, box, NAS), SNMP avec la communauté publique par défaut `public` (jamais celle du réseau) ;
  - lien « ouvrir » vers les interfaces web trouvées.
- **Système probable**, avec un niveau : *fiable* (annoncé par SMB / RDP, par la demande DHCP, par un service, ou empreinte nmap ≥ 95 %), *probable* (empreinte ≥ 85 %, ports caractéristiques, fabricant), *indicatif* (empreinte peu sûre ou TTL seul).

Le résultat est conservé et affiché à la réouverture de la fiche, avec sa date ; **Relancer** refait l'analyse.

## Enregistrer ou vérifier un client dans Authentification réseau
Depuis la fiche (opérateurs), le formulaire habituel d'*Authentification réseau* s'ouvre sans quitter la page :
- **Enregistrer dans Authentification réseau** (client non déclaré) : le formulaire est pré-rempli, chaque valeur proposée indique sa source :
  - adresse MAC du client ;
  - **nom** : alias, sinon nom DHCP, nom Windows (SMB / RDP), NetBIOS, mDNS, UPnP, SNMP ou DNS, sinon type et fabricant ;
  - **description** : système probable (si l'estimation n'est pas seulement indicative), modèle, fabricant et emplacement (« vu sur SW-… port … ») ;
  - **VLAN attribué** : VLAN actuel du client. Le choix d'un groupe le remplace par le VLAN et la validité par défaut du groupe.
  Tout se vérifie et se corrige avant **Enregistrer**. Une analyse préalable fournit souvent un meilleur nom.
- **Vérifier / modifier** (client déjà déclaré) : même formulaire, avec les valeurs enregistrées. La fiche signale les écarts avec le réseau :
  - VLAN attribué différent du VLAN où le client est vu ;
  - device désactivé ou expiré mais toujours en ligne ;
  - port d'accès sans authentification MAC (l'enregistrement n'y a pas d'effet) ;
  - nom annoncé sur le réseau différent du nom enregistré.
- Si le VLAN d'un device connecté change, la fiche propose de **redémarrer son port** pour qu'il rejoigne son nouveau VLAN.

## Actions sur un client
Depuis la fiche, bouton **Actions** (opérateurs) :
- **Autoriser / retirer l'autorisation** (appareil déclaré dans *Authentification réseau*).
- **Couper le port** où il est branché, ou le rétablir (client filaire sur un port d'accès, équipement géré). Même aperçu et confirmation que pour un port.
- **Bloquer sur le pare-feu** : crée une règle de blocage (voir ci-dessous).
- **Retirer de la liste** : il réapparaîtra s'il est revu sur le réseau.

## Blocage pare-feu
- Un routeur peut bloquer le client par **drop** (ignoré) ou **reject** (rejeté), sur le trafic qui traverse le routeur, et optionnellement sur l'accès au routeur lui-même.
- Le blocage est lié à la **MAC** du client. La règle vise son **adresse IP** : réservez-la (bail DHCP statique).
- **Application automatique** : **Bloquer maintenant** et **Supprimer le blocage** poussent aussitôt les règles sur le routeur, sans passer par la page Pare-feu. C'est la même tâche que le bouton « Appliquer » du pare-feu : sauvegarde des règles avant, annulation automatique en cas d'erreur. Il n'y a pas de prévisualisation.
- Si d'autres modifications du pare-feu de ce routeur sont en attente, elles partent en même temps : la fenêtre l'annonce avant le clic.
- Le client affiche :
  - **Blocage en cours** (orange, sablier) : application sur le routeur en attente ou en cours ;
  - **Bloqué** (rouge) : règle appliquée sur le routeur ;
  - **Blocage à appliquer** (orange) : règle créée mais pas appliquée (application en échec) ; réessayer depuis la page Pare-feu.
- La fenêtre du client liste chaque blocage, son état, un lien vers le pare-feu, et **Supprimer le blocage**.
- Un routeur où le client est déjà bloqué ne peut pas être choisi à nouveau.

## Limites
- Un appareil à adresse MAC aléatoire peut changer d'identité : le blocage ne le suit pas.
- L'analyse part du serveur : un client isolé par le pare-feu, en veille ou à pare-feu local (Windows, téléphones) répond peu ou pas. L'uptime n'est connu que pour les clients Wi-Fi (durée de connexion) et ceux qui répondent en SNMP `public`.
- Le système d'exploitation est une estimation, pas une certitude.
- Les clients derrière un équipement non géré ont un port approximatif (« derrière … »). Quand deux équipements adoptés se voient par leurs adresses MAC à travers un switch non adopté (ex. MainGW et BAD-8-01 à travers SW-DMZ), les clients vus sur ce lien restent comptés « derrière » le switch non adopté au lieu d'être ignorés des deux côtés. Il en va de même pour tout voisin LLDP non adopté, même d'un type inconnu (petit switch non géré qui annonce seulement son nom) : ex. HD96, branché sur PS308G derrière SW04 - Salle BLP (GigabitEthernet9), où SW04 voit aussi GW-BAD-1. Un switch qui revoit un client corrige toujours l'emplacement qu'il avait lui-même enregistré (port d'abord pris pour un port d'accès, puis reconnu montant). Entre deux emplacements « derrière », le port descendant l'emporte sur le port tourné vers le routeur principal (celui où l'on voit l'adresse MAC du routeur), qui voit aussi par diffusion des clients branchés ailleurs dans le VLAN : HD96 n'est plus placé derrière le port de BAD-8-01 vers SW-DMZ.

Voir aussi : [Pare-feu](pare-feu.md), [Ports et PoE](ports-poe.md), [Authentification réseau](acces-radius.md).
