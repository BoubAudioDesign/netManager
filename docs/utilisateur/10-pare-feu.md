# 10. Pare-feu

La page **Pare-feu** gère les règles de filtrage du routeur MikroTik. Le modèle reprend celui des zones UniFi : des zones (VLAN et ports regroupés), une matrice de flux entre zones, et des règles ordonnées.

> **Important** : les règles s'écrivent dans netManager, puis s'**appliquent** au routeur après sauvegarde et prévisualisation. Une règle n'est active sur le routeur qu'après application.

> **Capture à faire** : la matrice des flux, avec les zones en lignes et en colonnes (`images/pare-feu-matrice.png`).

## Les onglets

| Onglet | Contenu |
|---|---|
| **Zones** | Zones personnalisées, affectation des VLAN et des ports, et matrice des flux. |
| **Règles netManager** | Règles écrites dans netManager, dans leur ordre d'application. |
| **NAT** | Redirections de port et NAT source (masquerade), et règles de NAT en place sur le routeur. |
| **Règles du routeur** | Copie des règles réelles du routeur, comparée aux règles netManager. |
| **Listes d'adresses** | Listes d'adresses du routeur (ex. serveurs autorisés), utilisées par les règles de NAT et de filtrage. |
| **Services** | Groupes de ports (DNS, DHCP, HTTPS…), partagés par tous les routeurs. |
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
- une **source** et une **destination** (adresse, **liste du routeur**, zone) ;
- un **protocole** et des **ports** (TCP, UDP, ICMP, ou groupe de ports) ;
- un **commentaire**, et un état actif ou inactif.

Les règles sont évaluées dans l'ordre affiché. Glissez-déposez pour les réordonner. Le bouton **Ajouter une règle** ouvre le formulaire.

**Ordre d'application** : les règles d'état par défaut du routeur sont évaluées d'abord, puis les règles netManager dans leur ordre, puis les politiques de zones. Celles-ci ne sont pas répétées dans l'onglet : une ligne en donne le nombre, avec un lien vers la matrice des flux.

Un **verrou** (administrateurs) protège une règle contre les modifications. Pour une politique de zones, le verrou se pose depuis la case de la matrice.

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

## NAT

L'onglet **NAT** gère la traduction d'adresses du routeur. Quatre types de règles :

| Type | Usage |
|---|---|
| **Redirection de port** | Rendre un serveur interne joignable depuis Internet : un port du WAN est renvoyé vers une adresse interne (et un autre port si besoin). |
| **Redirection vers le routeur** | Renvoyer un trafic vers un service du routeur lui-même (exemple : forcer le DNS). |
| **Masquerade** | Faire sortir un réseau local vers Internet derrière l'adresse du routeur. |
| **NAT source fixe** | Faire sortir une machine ou un réseau avec une adresse précise. |

**Nouvelle règle de NAT** ouvre le formulaire. Les champs proposés dépendent du type : interface d'entrée (redirections) ou de sortie (NAT source), source, protocole, ports, adresse et port de traduction. L'interface peut être une **liste d'interfaces** du routeur, par exemple `WAN`. « TCP+UDP » crée deux règles sur le routeur.

Les règles sont évaluées dans l'ordre de la liste : la première qui correspond s'applique. Pour changer l'ordre, faites glisser une règle par sa poignée ⋮⋮ ; une ligne bleue montre où elle sera déposée. Une règle verrouillée ne peut être ni déplacée ni enjambée. Le nouvel ordre est envoyé au routeur à la prochaine application.

Les règles de NAT s'appliquent avec le reste du pare-feu : même bouton, même prévisualisation, même sauvegarde. Sur le routeur, elles se placent après les règles existantes, qui gardent leur priorité.

### Reprendre une règle existante

La section **NAT en place sur le routeur** affiche les règles lues au dernier **Lire le routeur**. Une règle créée à la main (dans Winbox) peut être **reprise** dans netManager : bouton **Reprendre** sur la ligne, ou **Tout reprendre**. À la prochaine application, la règle du routeur est modifiée sur place, sans être recréée. Une icône signale les règles reprises pas encore appliquées.

Préférez **Tout reprendre** : l'ordre actuel du routeur est conservé. Une règle reprise plus tard prend sa place d'origine parmi les règles déjà reprises. Une règle reprise seule passe après les règles manuelles restantes ; la prévisualisation le signale, car une règle plus générale peut alors la masquer.

Une **icône rouge** à côté du numéro d'une règle signale qu'une règle placée avant capte déjà son trafic. Exemple : une boucle locale qui envoie tout le trafic de l'adresse publique vers un serveur interne, placée avant la redirection du port 5000 vers le NAS. L'infobulle nomme la règle en cause. Glissez la règle signalée au-dessus, puis appliquez.

Ne peuvent pas être reprises : les règles du hotspot, les règles dynamiques, et celles qui utilisent un réglage que netManager ne gère pas (l'infobulle du bouton donne la raison).

Garde-fous : une redirection demande une interface d'entrée ou une adresse de destination, sinon tout le trafic interne serait redirigé. Un masquerade demande une interface de sortie.

Quand une règle limite la source à une **liste d'adresses**, cliquez sur le nom de la liste pour afficher ses adresses ; **Gérer la liste** ouvre l'onglet *Listes d'adresses*.

## Listes d'adresses

Une liste d'adresses regroupe des adresses sous un nom, utilisable dans les règles de NAT et de filtrage (par exemple `ProxmoxSRV` : les serveurs autorisés à joindre le NAS). Dans une règle de filtrage, choisissez **Liste du routeur** comme source ou destination ; dans le tableau des règles, survolez le nom de la liste pour voir ses adresses, cliquez pour l'ouvrir.

Une liste appartient à un routeur : pour utiliser la même liste sur deux routeurs, créez-la sur chacun. (Les anciens « groupes d'adresses » ont été remplacés par ces listes.)

- **Nouvelle liste** : un nom (fixe une fois créé), une description, et les adresses (IP, réseau, plage ou nom DNS), chacune avec un commentaire et une case *active*. **Ajouter des adresses** accepte plusieurs lignes d'un coup.
- **Autres listes du routeur** : listes lues au dernier **Lire le routeur**. Cliquez sur une liste pour la déplier. **Reprendre** la fait gérer par netManager, sans rien changer sur le routeur.
- **Ne plus gérer** : netManager oublie la liste ; elle reste telle quelle sur le routeur.

Une liste gérée s'applique avec le reste du pare-feu. Un point orange signale qu'elle diffère de ce qui a été lu sur le routeur. Les entrées dynamiques (ajoutées automatiquement par le routeur) ne sont jamais touchées.

## Services

L'onglet **Services** contient les groupes de ports : ensembles de ports, par exemple DNS, DHCP, NTP, ping. Le catalogue est éditable et partagé par tous les routeurs.

La politique **Limité** s'appuie sur ce catalogue. **Laisser passer des services essentiels** garde les services nécessaires au fonctionnement (DNS, DHCP, ping) même quand une zone est bloquée.

## Blocage d'un client

Un client peut être bloqué depuis sa fiche (chapitre 6). La règle apparaît dans l'onglet **Zones** (bandeau) et dans **Règles netManager** (icône). Le blocage est appliqué aussitôt, sans prévisualisation, avec les autres modifications en attente de ce routeur.

Attention : la règle vise une adresse IP. Si le client obtient une autre adresse, le blocage ne le suit pas. Réservez son adresse (bail DHCP statique).

## Droits

- **Lecture** : consultation.
- **Opérateur** : modifications des règles, des zones et des groupes, application.
- **Administrateur** : verrous, et tout ce que peut faire l'opérateur.

## Limites

- Pas de restauration en un clic d'une sauvegarde : prévue. Une sauvegarde se télécharge, et se restaure à la main.
- Le pare-feu ne gère que les routeurs MikroTik.

Voir aussi : [Clients](06-clients.md), [VLAN](07-vlan.md), [Routeur](11-routeur.md).
