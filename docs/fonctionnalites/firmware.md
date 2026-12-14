# Mise à jour du firmware

Pour les opérateurs et administrateurs. Mis à jour : 2026-12-14 (MikroTik).

## Ce que fait la fonction
- **Bibliothèque d'images** : dépôt d'un ou plusieurs fichiers `.ipe` (images HPE Comware 7) ou `.npk` (paquets RouterOS, voir [MikroTik](#mikrotik-routeros)) depuis l'interface, par glisser-déposer ou sélection. Une jauge suit chaque envoi. Le serveur conserve le nom d'origine, celui qui sera écrit sur la flash du switch. Il en déduit la famille et la version (« 5130EI-CMW710-R3507P18.ipe » → 5130EI, R3507P18) et calcule la somme MD5, à comparer avec celle publiée par HPE. Une image identique (même MD5) ou un nom déjà pris est refusé.
- **Mise à jour d'un switch HP 5130** (Comware 7). Le choix de l'image se fait au lancement : les images d'une autre famille ou de la version en service sont grisées. Toute la mise à jour se déroule dans le moteur, dans une file dédiée du worker, sans occuper les fils des tâches ordinaires.
  1. **Contrôles** : version en service, images de démarrage, contenu et place libre de la flash. Une image d'une autre famille est refusée. Si la version choisie est déjà l'image de démarrage principale, seul le redémarrage est proposé.
  2. **Sauvegarde** : `save force`, puis copie de la configuration dans netManager (exports de la fiche).
  3. **Place libre** : l'image et ses fichiers décompressés, plus une marge de 8 Mo. S'il manque de la place et que l'option **Libérer de la place** est cochée, les anciennes images `.bin` / `.ipe` qui ne servent à aucun démarrage sont supprimées. La plus petite qui suffit part en premier, sinon les plus grosses. Sans l'option, la mise à jour s'arrête en listant les fichiers supprimables. Les images en service et de secours ne sont jamais supprimées.
  4. **Transfert TFTP** : le switch télécharge l'image depuis netManager (`tftp <serveur> get …`). Une jauge affiche les octets transmis, le débit et le temps restant. Le transfert est inutile si le fichier est déjà sur la flash avec la même taille. La taille est contrôlée après le transfert.
  5. **Installation** : `boot-loader file flash:/<image>.ipe all main`, qui vérifie, décompresse et désigne l'image de démarrage principale de tous les membres (IRF compris). La sortie du switch apparaît dans la vue détaillée.
  6. **Vérification** des images de démarrage principales. Si l'option est cochée (par défaut), le `.ipe` est ensuite supprimé de la flash ; les images décompressées restent.
- **Redémarrage proposé à la fin**, jamais automatique. Le bouton **Redémarrer** lance une tâche qui :
  - enregistre la configuration (`save force`) et redémarre le switch ;
  - suit son arrêt, puis son retour (jusqu'à 25 min) ;
  - contrôle la version en service ;
  - relance une synchronisation.
  
  Si la version après redémarrage n'est pas celle attendue, la tâche échoue. Le switch ne ferme pas sa session SSH en redémarrant : la réponse à « reboot the device. Continue? » termine la commande, puis la disponibilité du port SSH sert à suivre l'arrêt et le retour.
- **État de chaque switch** sur la page Firmware, par rapport à la plus récente image déposée de sa famille. Les versions se comparent sur la release, puis le patch (R3507P18 > R3506P06 > R3113P05).
  - **À jour** (vert) : la version en service est au moins égale. Une version installée et active au prochain redémarrage compte aussi.
  - **R… disponible** (orange) : une image plus récente est déposée.
  - Une tâche en cours affiche sa jauge.
  - Le dernier échec reste affiché, sauf s'il est démenti par la version en service (redémarrage fait, mais fin de tâche non confirmée).
- « Redémarrage requis » disparaît aussi à la synchronisation suivante dès que la version en service est celle attendue, par exemple après un redémarrage fait hors de netManager.
- **Verrou de configuration** : tant qu'une mise à jour ou un redémarrage est en file ou en cours, toute tâche qui modifie l'équipement est refusée (HTTP 423, `Jobs::dispatch`) : ports, VLAN, PoE, enregistrement, etc. Les lectures (synchronisation, test, export) restent possibles. Une mise à jour ne démarre pas si une modification est en attente sur le switch.
- **Suivi** : fenêtre de suivi des tâches (étapes, détail des commandes, jauge) et page Firmware, qui affiche pour chaque switch la jauge de la tâche en cours, le résultat de la dernière tâche et « → R… au redémarrage » tant que la nouvelle version n'est pas active. La fiche de l'équipement indique « Redémarrage requis (R…) ».

## MikroTik (RouterOS)
Routeurs, switches CRS et bornes cAP (plug-in `mikrotik`, RouterOS 6 ou 7), dans la section *MikroTik (RouterOS)*. RouterOS n'installe des paquets qu'au démarrage : la mise à jour les dépose sur l'équipement, le redémarrage proposé à la fin les installe. Deux méthodes, au choix dans la fenêtre de mise à jour :
- **Téléchargement direct** : l'équipement interroge les serveurs MikroTik sur le **canal** choisi (stable, long-term, testing, development ; le canal est enregistré sur l'équipement) et télécharge lui-même la dernière version, avec tous ses paquets. Une jauge suit le pourcentage annoncé par l'équipement. S'il est déjà à jour, rien n'est téléchargé et la tâche se termine sans modification. Il faut un accès Internet depuis l'équipement.
- **Paquets de la bibliothèque** (méthode manuelle) : choisir le paquet principal `routeros-<version>-<arch>.npk`. netManager envoie en TFTP ce paquet **et les paquets complémentaires de même version** installés sur l'équipement (`wireless`, `wifi-qcom`, `container`…, lus à chaque synchronisation). Un paquet complémentaire absent de la bibliothèque bloque la mise à jour, car il serait désactivé au redémarrage : le déposer depuis l'archive « Extra packages » de mikrotik.com. Le nom du fichier donne le paquet, la version et l'architecture (`routeros-7.16.2-arm64.npk`, `routeros-mipsbe-6.49.10.npk` en RouterOS 6, sans architecture pour x86). Un paquet d'une autre architecture est grisé. Une version plus ancienne est possible et signalée « rétrogradation » : le redémarrage passe alors par `/system package downgrade`. Le passage en RouterOS 7 exige au moins la 6.49.

Déroulé commun :
1. **Contrôles** : version, architecture, paquets installés.
2. **Sauvegarde** : copie de la configuration dans netManager (exports de la fiche) et fichier `netmanager-avant-<version>.backup` sur l'équipement (dans `flash/` pour les modèles à 16 Mo de flash, dont la racine est en mémoire vive).
3. **Nettoyage** : les `.npk` restés à la racine (téléchargement précédent) sont supprimés, car ils seraient installés au redémarrage.
4. **Méthode manuelle** : contrôle de la place (mémoire vive libre pour les modèles à 16 Mo de flash, stockage sinon), transfert TFTP de chaque paquet (`/tool fetch mode=tftp`, jauge par fichier) et contrôle des tailles.
5. **Redémarrage proposé** : la tâche vérifie que les paquets sont prêts : fichiers `.npk` à la racine (méthode manuelle), ou état « Downloaded, please reboot… » du téléchargement direct (RouterOS 7 garde alors les paquets en interne, sans fichier visible). Ils sont perdus si l'équipement a redémarré entre-temps sur une racine en mémoire vive. Ensuite, elle redémarre l'équipement, suit l'arrêt et le retour du port API, puis contrôle la version. En cas d'échec de l'installation, l'équipement revient dans son ancienne version : la tâche échoue et renvoie à son journal.
6. **RouterBOOT** (chargeur des RouterBOARD) : s'il est plus ancien que celui livré avec la version en service, le redémarrage propose de le mettre à jour aussi (`/system routerboard upgrade`, puis second redémarrage suivi de la même façon).

**Recherche de mise à jour** : le bouton de rafraîchissement d'une ligne, ou **Vérifier les mises à jour** pour tous les MikroTik en ligne, lance une tâche `firmware_check`. L'équipement interroge les serveurs MikroTik sur son canal, sans rien modifier ; la dernière version publiée est gardée (`facts.firmware_latest`). L'indication **À jour** / **… disponible** compare la version en service à la plus récente connue : dernier paquet `routeros` déposé pour l'architecture, ou dernière version publiée vérifiée. « Pas encore vérifié » s'affiche tant qu'aucune des deux n'est connue.

Commandes appliquées : `/system backup save`, `/file remove` (anciens `.npk`), `/system package update set channel=…`, `check-for-updates`, `download` (méthode directe), `/tool fetch` (méthode manuelle), puis sur confirmation `/system reboot` ou `/system package downgrade`, et `/system routerboard upgrade` si demandé.

## Où
- Menu **Firmware**. Sections *Switches HP 5130* et *MikroTik (RouterOS)* : **Mettre à jour**, **Redémarrer**, recherche de mise à jour (MikroTik). Section *Images* : dépôt et suppression.
- Fiche d'un switch Comware 7 ou d'un MikroTik : bouton **Firmware**, qui ouvre directement la fenêtre de mise à jour de cet équipement.
- Dépôt, mise à jour et redémarrage sont réservés aux opérateurs et administrateurs. Le dépôt et la suppression d'images sont des actions globales, refusées aux comptes dont le groupe limite les équipements.

## Ce qui est appliqué sur l'équipement
`save force`, `tftp … get`, `delete /unreserved` (anciennes images si l'option est cochée, `.ipe` après installation), `boot-loader file … all main`, puis sur confirmation `reboot`. À la question « save current configuration? » du redémarrage, la réponse est non, car la configuration vient d'être enregistrée.

## Serveur TFTP
Intégré au worker ([décision 0008](../decisions/0008-tftp-integre-file-firmware.md)). Il n'écoute (UDP 69) que pendant un transfert. Il ne sert que le fichier choisi, et seulement à l'équipement concerné : son adresse d'administration, ou une autre de ses adresses si un seul transfert de ce fichier est autorisé. Toute autre demande reçoit « accès refusé », et l'écriture est toujours refusée. L'adresse donnée au switch est celle du serveur vue depuis le switch (interface de sortie). Le réglage `tftp_server_address` (table `settings`) la remplace si besoin.

## Limites
- HP 5130 en Comware 7 (plug-in `comware`) et MikroTik RouterOS 6 / 7 (plug-in `mikrotik`). Les autres plug-ins viendront ensuite.
- MikroTik : téléchargement direct, redémarrage et RouterBOOT validés sur une borne cAP ac (7.23.2 → 7.25.3). La méthode manuelle et la rétrogradation n'ont pas encore été essayées sur un équipement réel.
- Débit constaté : 140 à 200 Ko/s, car le switch ne négocie pas de blocs plus grands que 512 octets. Comptez 6 à 9 minutes pour un `.ipe` de 76 Mo.
- Un redémarrage du worker (déploiement) interrompt une mise à jour en cours. Elle se relance sans risque : un fichier déjà transféré n'est pas renvoyé, une image déjà installée mène directement au redémarrage.
- Pas d'annulation en cours de route.
- Taille maximale d'un dépôt : 512 Mo (vhost Apache).

Voir aussi : [inventaire](inventaire-decouverte.md), [supervision et journal](supervision-journal.md), [installation](../exploitation/installation.md).
