# 7. VLAN

La page **VLAN** gère les réseaux locaux virtuels : leur numéro, leur nom, leur propagation sur les switches et leur routage sur le routeur. Le routeur MikroTik est le maître des VLAN : c'est lui qui les crée en premier.

> **Capture à faire** : la liste des VLAN avec le formulaire d'un VLAN ouvert (`images/vlan.png`).

## Créer et modifier un VLAN

Cliquez sur **Nouveau VLAN**. Le formulaire comporte trois onglets, et un quatrième quand le VLAN a un serveur DHCP actif :

- **Général** : numéro, nom et couleur. Le nom est le même sur le routeur et sur les switches (par exemple VLAN 8 = « Vlan domotique »).
- **Réseau & DHCP** (en modification) : adresse, pool DHCP et options DNS, pour le routeur MikroTik. Le serveur DHCP existant est désactivé, pas supprimé. Si le routeur a plusieurs bridges (par exemple un bridge principal et un bridge audio), choisissez celui qui portera le VLAN. Le bridge principal est proposé par défaut. Pour un VLAN déjà créé sur le routeur, son bridge est affiché sans pouvoir être changé.
- **Baux DHCP** (serveur DHCP actif) : les appareils qui ont une adresse attribuée par le serveur DHCP du VLAN. Pour chacun : adresse IP, nom, adresse MAC, équipement et port où il est branché (ou SSID pour le Wi-Fi), bail statique ou échéance du bail. Un clic sur la ligne ouvre la fiche détail du client. Les baux sont ceux de la dernière collecte du routeur (indiquée en haut de l'onglet) ; **Actualiser** les relit.
- **Déploiement** (en modification) : les équipements concernés, et le plan de déploiement.

Un VLAN connecté directement au routeur n'a pas besoin de routage supplémentaire.

## Propager un VLAN

La propagation crée le VLAN sur les switches et met à jour les ports concernés.

1. Choisissez le VLAN à propager.
2. Choisissez les équipements ou les ports, de façon sélective. La propagation suit les liens trunk entre les équipements.
3. Cliquez sur **Propager sur les trunks** ou sur **Plan de propagation**.

Le plan affiche, par équipement, les commandes prévues. Les équipements déjà conformes sont indiqués « déjà conforme ». Rien n'est appliqué tant que vous ne confirmez pas.

Un équipement déjà conforme n'est pas modifié. Un routeur isolé (chapitre 3) n'entre pas dans le plan.

## Déployer

Le déploiement applique le plan équipement par équipement. Après application :

- les ports concernés affichent le sablier « mise à jour en cours » (chapitre 4) ;
- **Continuer vers le déploiement** enchaîne sur l'équipement suivant ;
- un message **Déploiement terminé** clôt l'opération.

Avec le réglage **Appliquer sans prévisualisation** (chapitre 13), le déploiement part après validation de tous les équipements.

## Routage du VLAN (routeur MikroTik)

Pour un VLAN routé, netManager prépare :

- une interface `vlan<numéro>-<nom>` ;
- un pool DHCP `nm-vlan<numéro>` et un serveur `dhcp-vlan<numéro>` ;
- les options DHCP et DNS.

Le VLAN n'a pas d'adresse de couche 3 tant qu'aucune interface routée n'a été créée. Le message **Pas encore d'interface routée** l'indique.

## Zone de pare-feu

Chaque VLAN peut être affecté à une zone du pare-feu (chapitre 10). La zone détermine les règles de trafic qui s'appliquent au VLAN.

## Limites

- Un routeur isolé (NAT) n'entre pas dans le plan de propagation et ne peut pas être routeur maître d'un VLAN.
- La suppression d'un VLAN sur les équipements n'est pas encore disponible.
- Une modification de VLAN sur un port montant demande une confirmation renforcée (chapitre 4).

Voir aussi : [Ports et PoE](04-ports-et-poe.md), [Authentification réseau](09-authentification-reseau.md), [Pare-feu](10-pare-feu.md).
