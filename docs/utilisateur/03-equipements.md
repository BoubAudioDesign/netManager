# 3. Équipements

Le menu **Équipements** liste tous les équipements du réseau : routeur, switches, bornes Wi-Fi, et les équipements découverts mais pas encore pris en charge.

## Les états d'un équipement

| État | Signification | Ce que vous pouvez faire |
|---|---|---|
| **En ligne** / **Hors ligne** | Joignable ou non lors du dernier ping. | Vérifier le réseau, relancer une synchronisation. |
| **En attente d'adoption** | Découvert (voisin LLDP, MNDP, CDP, ou client qui ressemble à un équipement réseau), mais pas encore géré. | **Adopter** pour le prendre en charge, **Ignorer** si ce n'est pas un équipement géré. |
| **Ignoré** | Masqué de la liste. | **Restaurer** pour le réafficher. |
| **Autre** | Ni plug-in ni SNMP. | Il est visible sur la carte, mais n'est ni collecté ni modifiable. |

Un badge **isolé** signale un routeur qui fait du NAT vers un autre réseau (voir plus bas). Le badge **principal** désigne le routeur principal.

> **Capture à faire** : la liste des équipements, avec un équipement en ligne, un en attente d'adoption et un ignoré (`images/liste-equipements.png`).

### Acquitter un équipement hors ligne

Un équipement débranché volontairement (équipement temporaire, matériel en réparation…) peut être **acquitté**. Il ne compte alors plus comme hors ligne dans la tuile *Équipements en ligne* du tableau de bord.

- Cliquez sur la cloche barrée à droite de « Hors ligne », dans la liste des équipements ou dans le panneau de l'équipement (opérateurs et administrateurs).
- La mention « acquitté » remplace la cloche. Survolez-la pour voir qui l'a acquitté et quand ; cliquez dessus pour annuler.
- Dès que l'équipement revient en ligne, l'acquittement est oublié : une nouvelle panne sera de nouveau signalée.
- Dans la liste des équipements, les pannes acquittées sont regroupées en bas, sous la ligne **Pannes acquittées (n)**, en grisé. Un clic sur cette ligne replie ou déplie la section ; le choix est retenu par le navigateur.

## Découvrir les équipements

Le bouton **Découvrir** lance une découverte. Netmanager lit le routeur principal, puis tous les switches et routeurs adoptés, et recherche leurs voisins. La découverte est aussi automatique, toutes les heures par défaut.

- Un équipement n'est découvert que s'il annonce sa présence (LLDP, MNDP ou CDP) **et** s'il est branché sur un équipement déjà adopté.
- Un switch qui n'annonce rien peut tout de même apparaître s'il est branché derrière un routeur, grâce à son adresse MAC (constructeur reconnu : Netgear, MikroTik, HP / H3C).
- Après le branchement d'un nouvel équipement sur un port connu, la découverte se lance environ une minute plus tard : il apparaît alors « En attente d'adoption » sans attendre la découverte horaire.

Si un équipement n'est pas trouvé, vous pouvez l'ajouter à la main avec **Ajouter** (voir chapitre 14).

## Adopter un équipement

1. Ouvrez l'équipement « En attente d'adoption ».
2. Vérifiez le **plug-in** (le pilote qui sait parler à cet équipement) : MikroTik, HP Comware, HP ProCurve, Netgear, ou SNMP générique. Un préfixe MAC HP / H3C désigne un switch, mais le plug-in (ProCurve ou Comware) se choisit à l'adoption.
3. Vérifiez l'adresse IP et les identifiants nécessaires (voir plus bas).
4. Cliquez sur **Adopter**.

Une fois adopté, l'équipement est interrogé à chaque collecte, et ses ports sont modifiables.

Un équipement qui n'est pas un équipement géré se retire avec **Ignorer**. Il ne sera plus proposé. Si vous le supprimez à la place, il réapparaîtra à la prochaine découverte s'il est encore présent.

## La fiche d'un équipement

Un clic sur un équipement ouvre sa fiche. Les onglets dépendent du plug-in et du rôle de l'équipement :

- **Ports** : la liste des ports, avec leur état, leur mode, leur VLAN et ce qui est branché (voir chapitre 4).
- **Clients** : les clients vus derrière cet équipement.
- **Voisins** : les équipements annoncés par LLDP ou MNDP, avec le bouton **Ajouter** pour créer le voisin dans l'inventaire.
- **Bornes** : les bornes Wi-Fi gérées par ce routeur (voir chapitre 8).
- **PoE** : pour les switches compatibles (chapitre 4).
- **Interfaces logiques** : VLAN, bridges et autres interfaces virtuelles.
- **Informations** : modèle, version, uptime, adresse d'administration et caractéristiques relevées à la collecte.
- **Historique** : les tâches passées sur cet équipement.

Les boutons d'action se trouvent dans l'en-tête de la fiche :

| Bouton | Effet |
|---|---|
| **Synchroniser** | Relit l'équipement tout de suite. L'avancement s'affiche dans la fenêtre de suivi (chapitre 12). |
| **Journal en direct** | Ouvre le journal du routeur ou du switch, en temps réel, quand le plug-in le permet (MikroTik aujourd'hui). Lecture seule. |
| **Enregistrer la config** | Enregistre la configuration de démarrage du switch. Il devient coloré quand le réglage « Ne pas enregistrer automatiquement » est activé (chapitre 13). |
| **Réparer l'auth. MAC** | Bouton orange : apparaît quand un switch a des ports en authentification MAC sans les réglages globaux nécessaires. Voir le chapitre 9. |
| **Firmware** | Switches HP 5130 (Comware 7) et MikroTik : ouvre la mise à jour du firmware de cet équipement (voir plus bas). |
| **Modifier** | Change le nom, l'adresse, le plug-in, le groupe, ou isole un routeur (voir plus bas). |
| **Supprimer** | Administrateurs seulement. Retire l'équipement de l'inventaire. |

![Fiche d'un switch : en-tête, boutons d'action et grille des ports](images/fiche-equipement.png)

*Figure 2 — Fiche du switch SW-3 : en-tête avec les boutons d'action, puis grille des ports.*

> **Capture à faire** : l'en-tête de la fiche avec le bouton **Réparer l'auth. MAC** et le bouton **Enregistrer la config** mis en avant (`images/fiche-equipement-actions.png`).

## Identifiants

Un équipement ne peut être lu ou modifié que si un identifiant lui est associé :

- **Identifiants de connexion** : nom d'utilisateur et mot de passe (SSH ou API selon le plug-in), utilisés pour se connecter à l'équipement.
- **Communauté SNMP** : pour la lecture SNMP et le sondage temps réel. Pour un switch Netgear S350 avec compte SSH, elle est facultative : sans SNMP, le switch est synchronisé par SSH, sans vitesse des liens, état PoE ni temps réel. Sur un switch neuf, activez d'abord SSH dans son interface web.

Les identifiants se saisissent dans **Paramètres → Identifiants** (administrateurs). Les mots de passe ne sont jamais affichés après enregistrement : seul un champ vide signifie « inchangé ».

Sans identifiant valide, la collecte échoue et l'équipement passe « En erreur ».

## Routeur isolé (NAT)

Un routeur qui fait du NAT vers un réseau distinct (par exemple un routeur de bâtiment annexe) peut être marqué **isolé** : **Modifier → Isoler ce routeur (NAT)**. Dans ce cas :

- le routeur reste géré (interfaces, pare-feu, journal, sondage) ;
- ce qui se trouve derrière lui n'est pas intégré (voisins, VLAN, wifi, clients) ;
- il est exclu de la propagation des VLAN.

Le formulaire signale les règles de NAT déjà présentes sur le routeur. Il n'isole pas automatiquement le routeur principal, qui fait aussi du NAT vers Internet.

À l'activation, netManager retire les clients, VLAN et voisins déjà enregistrés derrière ce routeur, puis relance une collecte. Les fiches d'équipements découverts derrière lui restent : supprimez-les à la main.

Les zones de routage distinctes sont prévues (chapitre 15, glossaire, et [feuille de route](../suivi/feuille-de-route.md)), pas encore disponibles.

## Mettre à jour le firmware d'un switch

Menu **Firmware**. Switches HP 5130 en Comware 7 ; pour les MikroTik, voir la section suivante.

**Déposer une image**
1. Dans la section *Images*, glisser un ou plusieurs fichiers `.ipe` dans le cadre, ou cliquer sur **les choisir**.
2. Une jauge suit l'envoi de chaque fichier, l'un après l'autre.
3. Comparer la somme **MD5** affichée avec celle publiée par HPE.

Gardez le nom d'origine du fichier : c'est celui qui sera écrit sur le switch.

**Savoir quels switches mettre à jour**

Chaque switch est comparé à la plus récente image déposée pour sa famille :
- **À jour** (vert) : la version en service est au moins égale ;
- **R… disponible** (orange) : une mise à jour est possible.

**Lancer la mise à jour**
1. Cliquer sur **Mettre à jour** sur la ligne du switch, ou sur **Firmware** dans sa fiche.
2. Choisir l'image. Celles d'une autre famille de switch ou de la version déjà en service sont grisées.
3. Options :
   - **Supprimer le fichier .ipe après l'installation** (cochée par défaut) : libère la place du fichier sur le switch ;
   - **Libérer de la place si nécessaire** : autorise la suppression d'anciennes images qui ne servent plus. Les images en service ne sont jamais supprimées.
4. **Lancer la mise à jour**.

La fenêtre de suivi et la ligne du switch montrent l'avancement :
- **Sauvegarde** : la configuration est enregistrée sur le switch et une copie est gardée dans netManager.
- **Contrôle de la place.**
- **Transfert de l'image**, avec jauge, débit et temps restant. Comptez de 6 à 9 minutes pour 76 Mo.
- **Installation** (plusieurs minutes), puis **vérification**.

Vous pouvez fermer la fenêtre de suivi ou changer de page : la mise à jour continue sur le serveur.

> **Pendant la mise à jour**, toute modification de configuration de ce switch est refusée (ports, VLAN, PoE…). La synchronisation reste possible.

**Redémarrer**

À la fin, la nouvelle version est installée mais pas encore active. La fiche du switch affiche « Redémarrage requis » et la page Firmware « → R… au redémarrage ».
1. Choisir le moment, car tout ce qui passe par le switch sera coupé de 5 à 10 minutes.
2. Cliquer sur **Redémarrer**.

netManager enregistre la configuration, redémarre le switch, attend son retour, puis vérifie qu'il fonctionne bien dans la nouvelle version.

## Mettre à jour un MikroTik

Menu **Firmware**, section *MikroTik (RouterOS)* : routeurs, switches CRS et bornes.

**Savoir s'il y a une nouvelle version**

Cliquer sur le bouton de rafraîchissement d'une ligne, ou sur **Vérifier les mises à jour** pour tous. Chaque MikroTik demande aux serveurs MikroTik la dernière version de son canal ; rien n'est modifié. La ligne affiche ensuite **À jour** ou **… disponible**.

**Lancer la mise à jour**
1. Cliquer sur **Mettre à jour**.
2. Choisir la méthode :
   - **Téléchargement direct** : l'équipement télécharge lui-même la dernière version du **canal** choisi (*stable* en général, *long-term* pour la plus éprouvée). Il lui faut un accès à Internet.
   - **Paquets de la bibliothèque** : pour un équipement sans Internet ou pour choisir la version. Déposer d'abord dans *Images* le paquet `routeros-…npk` de la bonne architecture (indiquée sous le modèle, par exemple *arm*), et les paquets indiqués « + wireless » sous le modèle, de même version (archive « Extra packages » sur mikrotik.com). Une version plus ancienne que celle en service est marquée « rétrogradation ».
3. **Lancer la mise à jour**.

netManager garde une copie de la configuration et crée une sauvegarde sur l'équipement, puis l'équipement télécharge les paquets (jauge). Rien n'est encore installé : RouterOS installe les paquets au redémarrage.

**Redémarrer**

La ligne affiche « → … au redémarrage ». Cliquer sur **Redémarrer** au bon moment : l'équipement et ce qui en dépend sont coupés de 1 à 5 minutes. Une seconde question propose de mettre aussi à jour le **RouterBOOT** (logiciel de démarrage de la carte) : répondre OK pour l'aligner sur la nouvelle version ; cela demande un second redémarrage, suivi automatiquement.

## Pourquoi un équipement n'apparaît pas

Voir le chapitre 14, section « Un équipement n'apparaît pas ».

Voir aussi : [Ports et PoE](04-ports-et-poe.md), [Topologie](05-topologie.md), [Authentification réseau](09-authentification-reseau.md).
