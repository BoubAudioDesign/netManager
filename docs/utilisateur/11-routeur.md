# 11. Routeur

La page **Routeur** présente le routeur principal (MikroTik) : ses interfaces, ses adresses IP, sa table de routage et les baux de ses serveurs DHCP. Si plusieurs routeurs sont gérés, une liste en haut de la page permet d'en choisir un autre.

> **Capture à faire** : la page Routeur, onglets Adresses IP et Routes (`images/routeur.png`).

## Ce que montre la page

La page a cinq onglets :

- **Interfaces** : nom, type, état, débit, et l'interface WAN (celle de la route par défaut). Le numéro de port est affiché seul ; le nom complet est dans l'infobulle (chapitre 4). En tête de l'onglet, les **liaisons Internet** (voir plus bas).
- **Adresses IP** : chaque adresse du routeur, avec son réseau et son interface. La colonne *VLAN* indique le VLAN de l'interface, avec un lien vers la page VLAN, où cette adresse se modifie (chapitre 7). L'origine indique si l'adresse est statique ou obtenue automatiquement (client DHCP du lien Internet, par exemple). Le badge *Accès netManager* marque l'adresse par laquelle netManager joint le routeur.
- **Routes** : la table de routage. Pour chaque route : destination, passerelle, interface de sortie, distance, origine (statique, connectée, DHCP, VPN…) et état. Une route *inactive* a une passerelle injoignable, ou elle est remplacée par une route plus prioritaire. Le badge *Par défaut* marque la route vers Internet. Des filtres permettent de n'afficher que les routes actives ou celles d'une origine.
- **Baux DHCP** : les adresses distribuées par le routeur, regroupées par serveur DHCP (un par VLAN en général). Un bail **dynamique** est attribué pour une durée limitée et peut changer. Un bail **statique** (réservé) garantit toujours la même adresse à l'appareil. Un clic sur le nom de l'appareil ouvre sa fiche.
- **Bande passante** : limites de débit et priorités (voir plus bas).

### Liaisons Internet

Une liaison Internet est une interface par laquelle le routeur sort vers Internet. Le routeur traduit les adresses du réseau local sur ces interfaces (NAT) et y bloque les connexions entrantes. Il y a deux façons de les définir :

- **Manuelle** (badge bleu *Manuel*) : vous choisissez l'interface. Icône globe en fin de ligne pour l'ajouter, corbeille pour la retirer.
- **Automatique** (badge orange *Auto*) : le routeur teste lui-même l'accès à Internet sur ses interfaces et ajoute celles qui y parviennent. Le commutateur **Détection automatique**, en haut de l'onglet, l'active ou la désactive.

Sur la face avant du routeur (fiche de l'équipement), une pastille **globe M** (manuelle) ou **globe A** (automatique) marque ces ports.

> **Attention** : si la détection examine toutes les interfaces, elle peut classer un réseau interne (un VLAN) comme liaison Internet. Ses appareils perdent alors l'accès au web, alors que le routeur lui-même continue de joindre Internet. Une confirmation supplémentaire est demandée dans ce cas ; mieux vaut limiter la détection à une liste d'interfaces externes, ou définir les liaisons à la main.

### Modifier une adresse ou une route

Réservé aux opérateurs et administrateurs.

- **Ajouter** : bouton *Ajouter une adresse* ou *Ajouter une route*, à droite de la barre d'outils.
  - Adresse : saisie avec son préfixe (`192.168.10.1/24`), sur une interface du routeur.
  - Route : une destination (`10.20.0.0/16`), une passerelle (adresse IP du routeur suivant, ou interface), une distance (la plus petite l'emporte quand deux routes visent la même destination) et une table (`main` en général).
- **Modifier** : clic sur la ligne.
- **Supprimer** : icône corbeille en fin de ligne.

Pour les baux DHCP :
- **Réserver** l'adresse d'un appareil : icône signet sur un bail dynamique, ou lien *Réserver cette adresse* sur la fiche du client. L'adresse proposée est celle qu'il a déjà ; vous pouvez en choisir une autre du même réseau.
- **Ajouter un bail statique** pour un appareil pas encore connecté : son adresse MAC et l'adresse voulue. Le serveur est trouvé d'après l'adresse.
- Un changement d'adresse est pris en compte quand l'appareil renouvelle son bail. Pour l'accélérer, redémarrez son port (chapitre 4).

Ne sont pas modifiables ici :
- les adresses obtenues automatiquement ;
- les adresses d'un VLAN (elles se changent depuis la page VLAN) ;
- les routes qui ne sont pas statiques.

Comme partout, la modification est d'abord **prévisualisée** : la fenêtre liste ce qui sera envoyé au routeur, puis **Appliquer** l'exécute. En cas d'échec, tout est annulé.

Une **confirmation supplémentaire** est demandée quand la modification peut couper un accès :
- modification ou suppression de l'adresse par laquelle netManager joint le routeur ;
- toute modification de la route par défaut (accès à Internet) ;
- une route qui détournerait le trafic vers le serveur netManager ;
- la détection automatique sur toutes les interfaces, une liaison Internet sur un réseau interne, ou le retrait de la liaison de la route par défaut.

Les données sont lues sur le routeur à chaque collecte ; la date de la dernière lecture est affichée en haut de la page. **Relire le routeur** lance une lecture immédiate.

Les ports du routeur se gèrent comme ceux d'un switch (chapitre 4) : renommage, état, redémarrage.

Avant chaque modification du routeur, netManager enregistre une **sauvegarde complète** de sa configuration (fiche de l'équipement, Sauvegardes). Si la sauvegarde échoue, rien n'est modifié.

### Bande passante

L'onglet **Bande passante** limite le débit Internet d'un appareil, d'un groupe, d'un VLAN ou d'une interface, ou lui donne la priorité. Seul le trafic vers et depuis Internet est concerné.

- **Nouvelle politique** : choisir la cible, puis :
  - la limite descendante ↓ (téléchargement) et montante ↑ (envoi), en Mbit/s. Laisser vide pour ne pas limiter ;
  - la priorité : haute, normale ou basse.
- Les liens **Limiter / prioriser…** ouvrent la même fenêtre, déjà remplie : fiche d'un client, fenêtre d'un VLAN, fenêtre d'un groupe (Paramètres), icône jauge d'une interface.
- **Capacité Internet** (bouton en haut de l'onglet) : le débit réel de votre abonnement, un peu en dessous du débit annoncé. La **priorité** ne fonctionne que si la capacité est définie : quand la liaison est pleine, les appareils prioritaires sont servis d'abord (la téléphonie, par exemple).
- La colonne **État** indique si la politique est en place sur le routeur. *À réappliquer* : le routeur ne correspond plus, souvent parce que l'adresse de l'appareil a changé. Ouvrez la politique et appliquez-la de nouveau. Réserver l'adresse de l'appareil (bail statique) évite ce cas.
- Pour un groupe, la limite est **partagée** par tous ses appareils.
- Les files de débit faites directement sur le routeur sont listées sous *Autres files du routeur*. Elles ne sont pas modifiées.

## Routeur isolé

Un routeur qui fait du NAT vers un réseau distinct peut être **isolé** depuis sa fiche (chapitre 3). Il reste visible sur cette page, mais ce qui se trouve derrière lui n'est pas intégré.

## Pare-feu

Les règles du routeur se gèrent dans la page **Pare-feu** (chapitre 10).

## Limites

Pas encore disponibles : DNS local. Bande passante : routeur MikroTik seulement. Les options avancées d'une route (vérification de la passerelle, adresse source préférée) ne se modifient pas depuis netManager. Voir la [feuille de route](../suivi/feuille-de-route.md).

Voir aussi : [Équipements](03-equipements.md), [Pare-feu](10-pare-feu.md), [Topologie](05-topologie.md).
