# Changelog

Une entrée par commit, la plus récente en haut, ajoutée **dans le commit lui-même** : date, version (`VERSION`) et résumé de ce que le commit apporte. Le détail de chaque version (cas d'origine, tables, opérations) se trouve dans le [journal des versions](docs/suivi/journal-des-versions.md). Règle : [conventions générales](docs/conventions/general.md#commits).

## 2027-01-01 — 0.3.0101
- Équipements : pannes acquittées regroupées dans une section repliable en bas de la liste.
- Netgear : invite SSH reconnue quand le nom du switch contient des espaces (« SW MIX LIVE »).
- Version : `0.3.MMDD` à partir de 2027 ; guide utilisateur : PDF régénéré en 0.3.0101.

## 2026-12-29 — 0.2.1229
- VLAN : choix du bridge sur un routeur qui en a plusieurs ; bridge par défaut = celui qui porte le plus de ports (`facts.bridges`, paramètre `bridge` de `vlan.propagate` / `vlan.l3`).
- Netgear S350 : SSH prioritaire, SNMP facultatif ; un switch neuf sans SNMP est collecté en ligne de commande (décision 0015).
- Guide utilisateur : PDF régénéré en 0.2.1229.

## 2026-12-23 — 0.2.1223
- Bulle d'aide « ? » (bas droite) : problèmes et suggestions suivis dans BugTrack, avec le compte netManager.
- Pannes de l'interface, du site et du moteur signalées à BugTrack ; site et moteur : sans message, valeur ni équipement (décision 0014).
- Installation : réglages `BUGTRACK_*` facultatifs dans `/etc/netmanager/secrets` ; déploiement : planificateur et worker arrêtés avant l'installation.

## 2026-12-19 — 0.2.12191 (guide utilisateur)
- PDF du guide utilisateur régénéré en 0.2.12191 (bande passante, baux DHCP des VLAN, débit des clients filaires, graphiques sur 1 h).
- Le script `genere-pdf.py` lit la version dans `VERSION`.
- Règle : régénérer le PDF avant chaque commit d'une nouvelle version (CLAUDE.md, conventions générales).

## 2026-12-19 — 0.2.12191
- Bande passante MikroTik (onglet *Bande passante* de la page Routeur) : limite ↓/↑ et priorité par client, groupe, VLAN ou interface, en files simples `nm-qos-<id>` exclues du fasttrack ; capacité Internet facultative pour la priorité ; état appliquée / à réappliquer ; débit en cours relevé en SNMP toutes les 10 s ; liens « Limiter / prioriser… » depuis les clients, VLAN, groupes et interfaces (décision 0013).
- Sauvegarde complète automatique avant toute écriture sur un routeur (bande passante, liaisons Internet, adresses, routes, baux DHCP).
- VLAN : onglet *Baux DHCP* (baux actifs, port du client, lien vers sa fiche).
- Clients filaires : mini-graphique de débit mesuré sur le port du switch ; couleurs montant / descendant unifiées.
- Graphiques de trafic ouverts sur 1 h partout ; repère du tableau de bord public aligné sur la souris.
- Correction : clients filaires affichés par intermittence sur le port montant de SW-WiFi.

## 2026-12-16 — 0.2.12151 (non publié : liaisons Internet, clients wifi)
- Page Routeur : liaisons Internet (liste WAN) en mode manuel ou automatique, commutateur de la détection Internet de RouterOS, ajout et retrait d'une liaison manuelle, prévisualisés, avec garde-fous ; pastille « globe A / M » sur les ports concernés (faces avant).
- Correction : les clients wifi disparaissaient environ 5 min sur 15 ; leur présence suit désormais la relecture du contrôleur CAPsMAN, et non la collecte de la borne.
- Dépannage : détection Internet de MikroTik qui classe des VLAN internes en WAN après une mise à jour (cas GW-BAD-1).

## 2026-12-15 — 0.2.12151 (non publié : page Routeur)
- Page Routeur en onglets : interfaces, adresses IP, routes, baux DHCP ; choix du routeur, relecture.
- Adresses IP et routes statiques : ajout, modification, suppression prévisualisés ; garde-fous (adresse d'accès de netManager, route par défaut, route couvrant le serveur) ; le routeur reste maître (décision 0012).
- Baux DHCP : liste par serveur et VLAN, ajout d'un bail statique, réservation d'un bail dynamique (aussi depuis la fiche client), modification et suppression.
- Validé sur MainGW : commentaire de route modifié puis rétabli, bail fictif ajouté puis supprimé.
- Feuille de route : restauration du pare-feu en priorité basse ; procédure de déploiement complétée.

## 2026-12-15 — 0.2.12151 (documentation)
- Plan et état d'avancement mis à jour : synthèse par phase, réalisations hors plan initial, prochaines étapes, points ouverts (vérifications à l'écran, firmware MikroTik, couleurs de VLAN) ; pistes proposées dans la feuille de route.

## 2026-12-15 — 0.2.12151
- Trafic (nouveau menu) : sondage SNMP de 10 s à 5 min (réglable par équipement), historique par paliers (brut, 5 min, 1 h, 1 jour ; 2 ans), jauges temps réel, graphique zoomable, liaisons suivies (Internet, VPN, trunks). Sondage SNMP de MainGW activé.
- Tableau de bord :
  - widgets à déplacer, redimensionner, ajouter ou retirer ; disposition enregistrée par utilisateur ;
  - widgets trafic d'un port, d'une liaison et vue switch (jauges verticales et % d'utilisation par port, bordure à la couleur du VLAN, teinte rouge hors ligne) ; clic sur un port : jauges et historique ;
  - tableaux enregistrés, partagés par les administrateurs (modèles), et lien public sans authentification pour un écran de contrôle (ajusté à l'écran, option d'affichage des clients).
- Pare-feu MikroTik : NAT (adoption à son rang, ordre par glisser-déposer, règles masquées signalées, effacement d'un champ par `unset`) ; listes d'adresses du routeur, qui remplacent les groupes d'adresses.
- Couleurs des graphiques et jauges réglables par utilisateur ; acquittement d'un équipement hors ligne ; touche Échap sur toutes les fenêtres ; noms d'équipements de netManager partout (voisins LLDP / MNDP / CDP).
- Journal : filtre d'enregistrement des tâches automatiques réussies.
- Correctifs : valeurs instantanées absentes au-delà de 200 ports affichés, page publique bloquée en erreur 429, copie du lien en HTTP.

## 2026-12-14 — 0.2.12141
- Firmware (nouveau menu) :
  - HP 5130 (Comware 7) : bibliothèque d'images `.ipe`, mise à jour dans une file dédiée du worker (save force, place sur la flash, transfert TFTP avec jauge, `boot-loader`), redémarrage proposé et suivi jusqu'au contrôle de la version ;
  - MikroTik (RouterOS 6 / 7) : téléchargement direct sur un canal ou paquets `.npk` de la bibliothèque en TFTP (paquets complémentaires compris), rétrogradation, RouterBOOT, recherche de mise à jour ;
  - serveur TFTP intégré au worker, verrou de configuration pendant la mise à jour, indication « À jour » / « … disponible » ;
  - validé sur SW-MAIN-5 (R3506P06 → R3507P18) et AP Salle BLP (7.23.2 → 7.25.3, RouterBOOT 6.48.7 → 7.25.3).
- Jauge d'avancement générique dans la fenêtre de suivi des tâches (`net_jobs.progress`).
- Wifi : listes blanches / noires par SSID (liste d'accès CAPsMAN), SSID classés par contrôleur en sections repliables.
- Carte : positions relatives à l'équipement amont, déplacement du sous-arbre, bouton « Position auto ».
- Netgear S350 : cages SFP reconnues et dessinées à part sur la face avant.
- Correctifs : redémarrage de port après changement de VLAN d'un appareil non situé (port RADIUS), bail affiché pour un client à deux baux.
- Guide utilisateur (`docs/utilisateur/`, PDF compris).

## 2026-12-11 — 0.2.12112
- Ports :
  - seul le numéro du port est affiché (nom complet au survol) ;
  - clonage de la configuration d'un trunk sur un ou plusieurs ports ;
  - pas de confirmation renforcée pour un port déconnecté ;
  - confirmation demandée aussitôt dans une fenêtre quand le switch l'exige.
- MikroTik : nom du port porté par le nom de l'interface (`ether8-<nom>`), renommage suivi dans la base (`interfaces.default_name`).
- Réglages globaux « Appliquer sans prévisualisation » et « Ne pas enregistrer automatiquement la configuration ».
- Application plus rapide d'une modification de port : plus de relecture complète de l'équipement en fin de tâche.
- Page Routeur sans informations d'avancement ; moins de bandeaux dans les pages (indicateurs et infobulles).
- Correctifs : indicateur de configuration non enregistrée (SQL MariaDB), garde-fou des switches en ligne de commande signalé à l'interface.

## 2026-12-11 — 0.2.12111 (commit `a98f88a`)
- Ajout de ce changelog, à mettre à jour à chaque commit.

## 2026-12-11 — 0.2.12111 (commit `7dd8e47`)
- Carte :
  - liaisons orientées de l'amont vers l'aval ;
  - charge mesurée sur le port amont, avec deux flèches colorées de part et d'autre du libellé ;
  - liens WAN vers « Internet » ;
  - informations au centre de la liaison ;
  - noms de ports LLDP normalisés.
- Routeur isolé (NAT) : option `devices.isolated` et détection du NAT MikroTik. Les zones de routage distinctes sont inscrites à la feuille de route (décision 0007).
- Switch sans port trunk : ses clients sont rattachés au VLAN natif du port amont.
- Clients :
  - adresse IP choisie selon l'ARP, le bail et le sous-réseau du VLAN, avec signalement des incohérences ;
  - emplacement corrigé ;
  - les entrées ARP périmées ne recréent plus un équipement décommissionné.
- Notifications affichées une seule fois.
- Listes : réordonnables par glisser-déplacer, sections repliables.
- Fenêtre de suivi des tâches et journal en direct des équipements MikroTik.
- Fiche client avec analyse réseau (nmap).
- Contrôle de liaison.
- Netgear S350 lu en ligne de commande.
- Réparation de l'authentification MAC Comware.
- Version 0.2.12101 (10/12) incluse : liste des clients par groupe, « Authentification réseau ».

## 2026-12-09 — 0.2.12091 (commit `ae6730d`)
- Pare-feu (blocage de client), VLAN (L3, DHCP, propagation sélective), actions sur les clients, ports, groupes d'accès.
- Documentation restructurée dans `docs/`.

## 2026-12-07 — 0.2.1207 (commits `e72b0e7`, `230122d`)
- Numéro de version, SNMP Netgear, doublons, bornes CAPsMAN.

## 2026-11-22 — avant versionnement (commits `1b3cf9e`, `215efe3`)
- Premier commit, puis module HP (Comware / ProCurve).
