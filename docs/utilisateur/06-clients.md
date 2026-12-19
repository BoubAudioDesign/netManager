# 6. Clients

La page **Clients** liste tous les appareils vus sur le réseau, filaires et Wi-Fi.

> **Capture à faire** : la liste des clients, avec les onglets Tous / Wifi / Filaires, un groupe replié et un client déclaré (`images/clients.png`).

## La liste

Pour chaque appareil : adresse IP, adresse MAC, port ou SSID, VLAN, signal et débit pour le Wi-Fi.

Pour un appareil filaire branché sur un switch géré, les colonnes **Signal** et **Débit** montrent le trafic mesuré sur son port : un petit graphique de la dernière heure (vert : reçu par l'appareil, bleu : envoyé, comme dans l'historique du port) et le débit actuel. Cliquez sur le graphique pour ouvrir l'historique du port. Si plusieurs appareils partagent le port (téléphone IP et PC, par exemple), l'infobulle le signale : la mesure est celle du port entier. Un appareil vu seulement derrière un port montant n'a pas de mesure.

- **Onglets** : Tous, Wifi, Filaires.
- **Recherche**, filtre **En ligne uniquement**, filtre par **groupe**.
- Sans filtre de groupe, la liste est découpée en sections : un groupe par section, puis **Sans groupe** (déclarés sans groupe) et **Non déclarés**.
- Chaque section se replie d'un clic sur son en-tête. **Alt + clic** replie ou déplie toutes les sections. Pendant une recherche, tout est déplié.
- Un client déclaré dans **Authentification réseau** affiche son nom et un liseré de la couleur de son groupe.

### En ligne et hors ligne

Un client disparaît de la liste des clients en ligne après 10 minutes sans signal, puis il est purgé automatiquement.

Une adresse connue seulement par un bail DHCP ou une entrée ARP périmée est notée « jamais vu », sans date de dernière présence, puis purgée après la même durée.

### Adresse IP

Quand le routeur connaît plusieurs adresses pour un même appareil (par exemple après un changement de VLAN), netManager retient :

1. l'entrée ARP active ;
2. puis le bail DHCP actif ;
3. puis l'entrée ARP périmée.

Une adresse qui n'appartient pas au sous-réseau du VLAN où le client est vu est signalée en orange (⚠), dans la liste et sur la fiche. Le VLAN 1 n'est pas contrôlé, car il ne désigne pas le même réseau d'un site à l'autre.

### Switch sans VLAN

Un switch sans aucun port trunk ne peut transporter vers l'amont qu'un seul VLAN : celui de son port amont. Ses clients sont rattachés à ce VLAN. La fiche du switch affiche alors le badge **Sans trunk · VLAN n (amont)**.

## La fiche d'un client

Un clic sur un client ouvre sa fiche. Elle est accessible depuis la page Clients, la carte, le panneau d'un switch, la page Authentification réseau (bouton ⓘ) et la règle de blocage du pare-feu.

La fiche réunit :

- **Identité** : IP, MAC, fabricant (d'après le préfixe MAC), ou « MAC aléatoire (privée) ».
- **Type d'appareil** : téléphone, ordinateur, imprimante, téléphone IP, etc., déduit de l'analyse.
- **Connexion** : en ligne ou non, équipement, port ou SSID, VLAN, signal, débits, depuis quand (Wi-Fi), uptime, nombre de sauts, première et dernière apparition.
- **Bail DHCP** lu sur le routeur : statique ou dynamique, serveur, expiration, classe annoncée par le client (par exemple « MSFT 5.0 » pour Windows). Si le bail est dynamique, **Réserver cette adresse** ouvre la page Routeur pour que l'appareil garde toujours la même adresse (chapitre 11).
- **Port d'accès** (filaire) : état, vitesse, PoE, mode VLAN, authentification MAC.
- **Authentification réseau** : appareil déclaré ou non, groupe, utilisateur, état et cinq dernières authentifications RADIUS.
- **Blocages pare-feu**, avec un lien vers les règles.
- **Analyse réseau** (voir ci-dessous).

## Analyse réseau

Le bouton **Analyser** interroge l'appareil **en lecture seule** depuis le serveur. Comptez quelques secondes pour un client ouvert, et 2 à 3 minutes pour un client protégé par un pare-feu.

L'analyse comprend :

- un ping (latence, TTL) et le nom DNS inverse ;
- un scan nmap des 1000 ports TCP les plus courants et de 11 ports UDP courants, avec les versions des services, une estimation du système d'exploitation et de l'uptime ;
- des scripts de lecture seule : titre et serveur web, certificat HTTPS, nom et version Windows (SMB, RDP), NetBIOS, SNMP, UPnP, services mDNS, imprimantes ;
- des sondes propres à netManager : bannières SSH et FTP, noms NetBIOS et mDNS, modèle annoncé, description UPnP, SNMP avec la communauté publique par défaut ;
- un lien **ouvrir** vers les interfaces web trouvées.

Le **système probable** est donné avec un niveau :

- **fiable** : annoncé par SMB ou RDP, par la demande DHCP, par un service, ou empreinte nmap à 95 % ou plus ;
- **probable** : empreinte à 85 % ou plus, ports caractéristiques ou fabricant ;
- **indicatif** : empreinte peu sûre, ou TTL seul.

Le résultat est conservé et réaffiché à la réouverture de la fiche, avec sa date. **Relancer** refait l'analyse.

Un client isolé par le pare-feu, en veille, ou protégé par un pare-feu local (Windows, téléphone) répond peu ou pas du tout.

## Enregistrer un client dans Authentification réseau

Depuis la fiche, le bouton **Enregistrer dans Authentification réseau** ouvre le formulaire habituel, pré-rempli. Chaque valeur proposée indique sa source :

- **Adresse MAC** du client ;
- **Nom** : alias, sinon nom DHCP, nom Windows, NetBIOS, mDNS, UPnP, SNMP ou DNS, sinon type et fabricant ;
- **Description** : système probable, modèle, fabricant et emplacement (« vu sur SW-… port … ») ;
- **VLAN attribué** : le VLAN actuel du client. Choisir un groupe le remplace par le VLAN et la validité par défaut de ce groupe.

Vérifiez et corrigez avant **Enregistrer**. Une analyse préalable donne souvent un meilleur nom.

Pour un client déjà déclaré, **Vérifier / modifier** ouvre le même formulaire. La fiche signale les écarts avec le réseau :

- VLAN attribué différent du VLAN où le client est vu ;
- appareil désactivé ou expiré, mais toujours en ligne ;
- port d'accès sans authentification MAC (l'enregistrement n'a alors pas d'effet) ;
- nom annoncé sur le réseau différent du nom enregistré.

Si le VLAN d'un appareil connecté change, la fiche propose de **redémarrer son port** pour qu'il rejoigne son nouveau VLAN.

## Actions sur un client

Le bouton **Actions** de la fiche (opérateurs) propose :

- **Autoriser** ou **retirer l'autorisation** (appareil déclaré dans Authentification réseau) ;
- **Couper le port** où il est branché, ou le rétablir (client filaire sur un port d'accès). Même aperçu et même confirmation que pour un port ;
- **Bloquer sur le pare-feu** (voir ci-dessous) ;
- **Retirer de la liste** : il réapparaîtra s'il est revu sur le réseau.

## Blocage sur le pare-feu

Un routeur peut bloquer un client, en mode **drop** (ignoré) ou **reject** (rejeté), sur le trafic qui traverse le routeur, et éventuellement sur l'accès au routeur lui-même.

- Le blocage est lié à l'**adresse MAC** du client, mais la règle vise son **adresse IP**. Réservez cette adresse (bail DHCP statique), sinon le blocage ne suit pas le client s'il change d'adresse.
- **Bloquer maintenant** et **Supprimer le blocage** appliquent aussitôt la règle sur le routeur. Il n'y a pas de prévisualisation. La sauvegarde des règles est faite avant, et l'application est annulée en cas d'erreur.
- Si d'autres modifications du pare-feu de ce routeur sont en attente, elles partent en même temps. La fenêtre l'annonce avant le clic.

Le client affiche alors :

- **Blocage en cours** (orange, sablier) : application en attente ou en cours ;
- **Bloqué** (rouge) : règle appliquée sur le routeur ;
- **Blocage à appliquer** (orange) : règle créée mais non appliquée, après un échec. Réessayez depuis la page Pare-feu (chapitre 10).

Un routeur où le client est déjà bloqué ne peut pas être choisi à nouveau.

## Limites

- Un appareil à adresse MAC aléatoire peut changer d'identité : le blocage ne le suit pas.
- Le système d'exploitation est une estimation, pas une certitude.
- Les clients derrière un équipement non géré ont un port approximatif (« derrière … »).

Voir aussi : [Pare-feu](10-pare-feu.md), [Ports et PoE](04-ports-et-poe.md), [Authentification réseau](09-authentification-reseau.md).
