# 10. Pare-feu

La page **Pare-feu** gère les règles de filtrage du routeur MikroTik. Le modèle reprend celui des zones UniFi : des zones (VLAN et ports regroupés), une matrice de flux entre zones, et des règles ordonnées.

> **Important** : les règles s'écrivent dans netManager, puis s'**appliquent** au routeur après sauvegarde et prévisualisation. Une règle n'est active sur le routeur qu'après application.

> **Capture à faire** : la matrice des flux, avec les zones en lignes et en colonnes (`images/pare-feu-matrice.png`).

## Les onglets

| Onglet | Contenu |
|---|---|
| **Zones** | Zones personnalisées, affectation des VLAN et des ports, et matrice des flux. |
| **Règles netManager** | Règles écrites dans netManager, dans leur ordre d'application. |
| **Règles du routeur** | Copie des règles réelles du routeur, comparée aux règles netManager. |
| **Groupes** | Groupes d'adresses et groupes de ports (services). |
| **Sauvegardes** | Copies des règles faites avant chaque application. |

## Zones

Une zone regroupe des VLAN et des ports. La zone **Routeur** désigne le routeur lui-même. Une zone par VLAN est proposée par défaut ; vous pouvez aussi créer une **Nouvelle zone**.

## Matrice des flux

La matrice croise la zone source et la zone de destination. Chaque case porte une politique :

- **Autorisé** (par défaut) ;
- **Limité** : seuls les services choisis dans le catalogue sont autorisés ;
- **Bloqué** : tout est refusé.

Les flux entre les interfaces d'une même zone ne sont pas concernés. La politique par défaut s'applique aux paires non précisées.

## Règles netManager

Une règle contient :

- une **action** : **Autoriser**, **Bloquer (silencieux)**, **Rejeter (avec réponse)** ;
- un **trafic** : traversant le routeur (entre réseaux et Internet), ou à destination du routeur lui-même ;
- une **source** et une **destination** (adresse, groupe d'adresses, zone) ;
- un **protocole** et des **ports** (TCP, UDP, ICMP, ou groupe de ports) ;
- un **commentaire**, et un état actif ou inactif.

Les règles sont évaluées dans l'ordre affiché. Glissez-déposez pour les réordonner. Le bouton **Ajouter une règle** ouvre le formulaire.

**Ordre d'application** : les règles d'état par défaut du routeur sont évaluées d'abord, puis les règles netManager dans leur ordre, puis les politiques de zones.

Un **verrou** (administrateurs) protège une règle contre les modifications.

## Appliquer les modifications

1. Modifiez les règles, les zones ou les politiques. La liste **Modifications à appliquer** les rassemble.
2. Cliquez sur **Sauvegarder puis appliquer**. La prévisualisation affiche le diff entre les règles actuelles du routeur et celles que netManager veut appliquer.
3. Confirmez.

Une sauvegarde des règles est faite avant chaque application et se retrouve dans l'onglet **Sauvegardes** (**Télécharger**). Si l'application échoue, elle est annulée automatiquement.

Quand le routeur est déjà à jour, la page l'indique : « Le routeur est déjà à jour. »

Avec le réglage **Appliquer sans prévisualisation** (chapitre 13), la prévisualisation est confirmée automatiquement. La sauvegarde et l'annulation en cas d'échec restent actives.

## Lire le routeur

**Lire le routeur** copie les règles réelles du routeur dans netManager, pour les comparer avec les règles écrites. C'est une lecture seule : elle ne modifie rien. Les différences sont signalées dans l'onglet **Règles du routeur**.

Une règle présente sur le routeur mais absente de netManager est un signe qu'elle a été ajoutée à la main dans Winbox. Vous pouvez la reprendre dans netManager, ou la laisser.

## Groupes et services

- **Groupes d'adresses** : listes d'adresses IP ou de réseaux, réutilisables dans plusieurs règles.
- **Groupes de ports** (services) : ensembles de ports, par exemple DNS, DHCP, NTP, ping. Le catalogue est éditable.

La politique **Limité** s'appuie sur ce catalogue. **Laisser passer des services essentiels** garde les services nécessaires au fonctionnement (DNS, DHCP, ping) même quand une zone est bloquée.

## Blocage d'un client

Un client peut être bloqué depuis sa fiche (chapitre 6). La règle apparaît dans l'onglet **Zones** (bandeau) et dans **Règles netManager** (icône). Le blocage est appliqué aussitôt, sans prévisualisation, avec les autres modifications en attente de ce routeur.

Attention : la règle vise une adresse IP. Si le client obtient une autre adresse, le blocage ne le suit pas. Réservez son adresse (bail DHCP statique).

## Droits

- **Lecture** : consultation.
- **Opérateur** : modifications des règles, des zones et des groupes, application.
- **Administrateur** : verrous, et tout ce que peut faire l'opérateur.

## Limites

- Pas de NAT (redirections de ports, masquerade) : prévu.
- Pas de restauration en un clic d'une sauvegarde : prévue. Une sauvegarde se télécharge, et se restaure à la main.
- Le pare-feu ne gère que les routeurs MikroTik.

Voir aussi : [Clients](06-clients.md), [VLAN](07-vlan.md), [Routeur](11-routeur.md).
