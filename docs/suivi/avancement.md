# Avancement

Point d'avancement. Mis à jour : 2027-01-01. Version : **0.3.0101** (`VERSION`), installée le 01/01/2027.

## Synthèse

| Phase | État |
|---|---|
| 0 à 6 — socle, découverte, lecture, écriture switching, VLAN par MAC, wifi | ✅ réalisées |
| 7 — routeur | 🟠 pare-feu, NAT, listes d'adresses, VLAN L3 / DHCP faits, adresses IP, routes statiques, baux DHCP statiques et liaisons Internet (page Routeur) faits, bande passante (files simples) faite ; DNS, reprise des files faites à la main, restauration du pare-feu à venir |
| 8 — finalisation | ⬜ à venir |
| Hors plan | ✅ firmware, trafic historisé, tableaux de bord partagés et écran de contrôle public |

En chiffres : 5 plug-ins (`mikrotik`, `comware`, `procurve`, `netgear`, `snmp`) ; 295 tests du moteur ; 15 décisions d'architecture ; guide utilisateur en 17 chapitres (PDF).

## Réalisé

### Inventaire et découverte
- Découverte depuis le routeur (ARP, DHCP, MNDP / LLDP, CAPsMAN), identification SNMP, fusion des doublons, équipements ignorés restaurables.
- **10/12** : voisins périmés écartés (port déconnecté, appareil changé de prise) ; ajout à l'inventaire d'un équipement voisin depuis la fiche et le panneau latéral. Découverte derrière les Netgear S350 (voisins LLDP lus en ligne de commande, la LLDP-MIB étant absente). Plug-in Netgear revu : configuration lue en CLI, écriture vérifiée, trunk à PVID taggé. Panneau de port : activation immédiate et redémarrage du port. Découverte des switches parmi les clients d'après le préfixe MAC, rattachés sur la carte d'après la table MAC ; clients vus derrière un switch non adopté rattachés à celui-ci ; annonces LLDP / MNDP vues par une interface VLAN ignorées pour le câblage. Confirmation renforcée proposée quand le garde-fou vient du plug-in. Port déconnecté vidé aussitôt, découverte automatique à la connexion d'un port. Listes réorganisables par glisser-déplacer (ordre conservé par utilisateur). Comware : VLAN d'un trunk affichés et appliqués exactement comme `port trunk permit vlan`. Un équipement décommissionné n'est plus reproposé à partir d'une entrée ARP périmée. Clients derrière un petit switch non géré (voisin LLDP inconnu) situés sur le bon port ; le port tourné vers le routeur ne les déplace plus. Messages de confirmation affichés une seule fois. Adresse IP d'un client choisie selon le VLAN où il est vu, incohérence signalée. Routeur isolé (NAT) : ce qui est derrière lui n'est plus intégré ; zones de routage prévues. Clients d'un switch sans VLAN rattachés au VLAN du port amont. Carte : liaisons orientées, charge des liaisons et liens WAN.

### Topologie
- Carte routeur → switches → bornes, positions mémorisées, disposition automatique, liens borne ↔ borne masqués, piles de switches.
- **09/12** : couleur des équipements connus selon leur groupe ; liste des clients dans le panneau d'un switch, avec le port quand il est connu.
- **14/12** : positions figées relatives à l'équipement amont, sous-arbre entraîné au déplacement, retour au placement automatique depuis le panneau de l'équipement.

### Ports et PoE
- Face avant, ports combo SFP, VLAN par défaut et VLAN actif (authentification MAC), PoE, voisins, configuration de plusieurs ports, rebond de port.
- **09/12** : renommage du port (équipement et netManager), compteur dans les lots, indicateur « mise à jour en cours », rafraîchissement automatique à la fin d'une tâche, regroupement des commandes indépendantes sur un même port, ordre VLAN / authentification MAC corrigé, vérification après application (un refus silencieux est détecté).
- **10/12** : contrôle de liaison (port qui ne reçoit ou n'émet rien, câble suspect) pour tous les plug-ins ; MAC distante des ports connectés ; section *Connexion* du panneau de port avec autorisation RADIUS. Authentification MAC Comware : détection et réparation des réglages globaux manquants (activation, domaine, schéma RADIUS).
- **14/12** : cages SFP des Netgear S350 reconnues (description matérielle SNMP).

### Firmware
- **14/12** : mise à jour du firmware des HP 5130 (Comware 7) :
  - bibliothèque d'images `.ipe` ;
  - file dédiée du worker ;
  - serveur TFTP intégré avec jauge ;
  - sauvegarde préalable ;
  - verrou de configuration ;
  - redémarrage proposé à la fin et suivi.
  
  Validé sur SW-MAIN-5 : R3506P06 → R3507P18. Le transfert TFTP a été validé avec un fichier de test ; l'image était déjà sur la flash.
- **14/12** : mise à jour des MikroTik (RouterOS 6 / 7) :
  - téléchargement direct par l'équipement (canal au choix) ou paquets `.npk` de la bibliothèque en TFTP, paquets complémentaires compris ;
  - sauvegarde `.backup` et copie de la configuration, rétrogradation, RouterBOOT (second redémarrage) ;
  - recherche de mise à jour sans modification (`firmware_check`), « À jour » / « … disponible ».
  
  Validé sur AP Salle BLP (cAP ac) en téléchargement direct : RouterOS 7.23.2 → 7.25.3 (retour en 175 s), puis RouterBOOT 6.48.7 → 7.25.3 (second redémarrage, 43 s). Reste à essayer sur un équipement réel : la méthode manuelle (paquets de la bibliothèque en TFTP) et la rétrogradation.

### Plug-ins
- `mikrotik` (bridge ROS 7, CRS1xx, CAPsMAN), `comware` (HP 5130), `procurve` (HP 2510G), `netgear` (S350 : SSH prioritaire en lecture et écriture, SNMP facultatif pour l'état temps réel), `snmp` générique.

### Temps réel et configuration
- Sondage SNMP rapide, traps, configuration SNMP depuis l'interface, sauvegarde de la configuration, export pour tous les modules.

### Trafic et tableaux de bord
- **15/12** : page Trafic : sondage de 10 s à 5 min (réglable par équipement), historique par paliers (brut 24 h, 5 min 8 j, 1 h 90 j, 1 j 2 ans), jauges temps réel, graphique zoomable, liaisons suivies (Internet, VPN, trunks). Sondage SNMP activé sur MainGW (accès Internet, WireGuard).
- **15/12** : tableau de bord en widgets : réorganisation par glisser-déposer, largeur réglable, ajout et retrait, disposition enregistrée par utilisateur.
- **15/12** : widgets trafic d'un port, d'une liaison et vue switch (jauges verticales et % d'utilisation par port, bordure à la couleur du VLAN, teinte rouge hors ligne) ; clic sur un port : jauges et historique, avec le client branché.
- **15/12** : tableaux de bord enregistrés, partagés par les administrateurs (modèles) et publiables par lien sans authentification (écran de contrôle).
- **15/12** : page publique ajustée à l'écran (HD), rafraîchie en continu, option d'affichage des clients.
- **15/12** : couleurs des graphiques, jauges, seuils d'utilisation et faces avant, réglables par utilisateur (bouton palette).

### Routeur
- **15/12 (non publié)** : page Routeur en onglets *Interfaces*, *Adresses IP* et *Routes* (lecture seule) ; choix du routeur ; VLAN de chaque adresse, adresse d'accès de netManager, route par défaut, filtres par table, origine et état ([fonctionnalité](../fonctionnalites/routeur.md)). Déployée sur le serveur de test le 15/12.
- **27/12** : VLAN : choix du bridge sur un routeur qui en a plusieurs ; bridge par défaut = celui qui porte le plus de ports ([fonctionnalité](../fonctionnalites/vlans.md)).
- **29/12** : Netgear S350 : SSH prioritaire, SNMP facultatif ; un switch neuf sans SNMP est collecté en ligne de commande ([décision 0015](../decisions/0015-netgear-ssh-prioritaire.md)).
- **30/12** : Netgear : invite SSH reconnue quand le nom du switch contient des espaces (SW MIX LIVE injoignable en SSH).
- **31/12** : liste des équipements : pannes acquittées regroupées dans une section repliable en bas du tableau.
- **19/12 (non publié)** : bande passante MikroTik : limites et priorités par client, groupe, VLAN ou interface (files simples `nm-qos-<id>`, exclusion du fasttrack, capacité Internet facultative), onglet *Bande passante* de la page Routeur ([fonctionnalité](../fonctionnalites/bande-passante.md)). Sauvegarde complète automatique avant toute écriture sur un routeur.
- **19/12 (non publié)** : fiche VLAN : onglet *Baux DHCP* (baux actifs, port du client, lien vers sa fiche) quand un serveur DHCP est actif ([fonctionnalité](../fonctionnalites/vlans.md)).
- **19/12 (non publié)** : liste des clients : pour un client filaire, mini-graphique de débit de la dernière heure et débit actuel, mesurés sur le port du switch ; clic → historique du port ([fonctionnalité](../fonctionnalites/clients.md)).
- **19/12 (non publié)** : correction des clients filaires affichés par intermittence sur le port montant de SW-WiFi au lieu de leur port réel (port en authentification MAC menant à un équipement adopté : désormais traité comme montant) ([fonctionnalité](../fonctionnalites/clients.md)).
- **16/12 (non publié)** : correction des clients wifi qui disparaissaient par intermittence (environ 5 min toutes les 15 min) : leur présence suit désormais la relecture du contrôleur CAPsMAN et non la collecte de la borne ([fonctionnalité](../fonctionnalites/clients.md)).
- **15/12 (non publié)** : liaisons Internet (liste WAN) en mode manuel ou automatique, commutateur de la détection Internet de RouterOS, pastille sur les ports concernés ([fonctionnalité](../fonctionnalites/routeur.md)). Fait suite à la coupure du web derrière GW-BAD-1 (VLAN internes classés WAN par la détection).
- **15/12 (non publié)** : ajout, modification et suppression des adresses IP et des routes statiques, prévisualisés, avec garde-fous (adresse d'accès de netManager, route par défaut, route vers le serveur netManager) ; le routeur reste maître ([décision 0012](../decisions/0012-adresses-et-routes-routeur-maitre.md)). Validé sur MainGW : commentaire d'une route statique modifié puis rétabli (relecture de fin de tâche en 2 s) ; garde-fous vérifiés en prévisualisation (route par défaut, adresse d'accès, route couvrant le serveur).
- **15/12 (non publié)** : baux DHCP : onglet *Baux DHCP* (sections par serveur et VLAN, nom de l'appareil, fiche client), ajout, réservation d'un bail dynamique, modification et suppression d'un bail statique ; lien *Réserver cette adresse* sur la fiche client. Validé sur MainGW : bail statique fictif ajouté puis supprimé ; contrôles vérifiés en prévisualisation (adresse déjà attribuée, hors réseau, serveur déduit). Reste à valider sur un vrai appareil : réservation d'un bail dynamique (`make-static`).

### Clients
- Filaires et Wi-Fi, classification, hors ligne après 10 minutes puis purge.
- **09/12** : actions sur un client (autoriser, couper ou rétablir le port, bloquer sur le pare-feu, retirer de la liste) ; état du blocage (appliqué ou à appliquer) ; suppression du blocage.
- **10/12** : fiche détail d'un client accessible depuis toutes les pages (carte, panneau de switch, équipement, Clients, Authentification réseau, pare-feu) : fabricant, connexion, port, authentification réseau, blocages ; analyse réseau à la demande (ports ouverts, services, noms NetBIOS / mDNS / UPnP, SNMP, système probable). Puis nmap sur le serveur : 1000 ports TCP, UDP, empreinte du système, uptime estimé, scripts de découverte (SMB, RDP…) ; bail DHCP du routeur sur la fiche, dont la classe annoncée par le client. Enregistrement dans Authentification réseau depuis la fiche (formulaire pré-rempli), vérification des écarts (VLAN, état, authentification MAC du port, nom) et modification. Carte : les clients suivent leur switch ou routeur quand on le déplace (sauf ceux placés à la main). Version 0.2.12101 : liste des clients par groupe (comme Authentification réseau), page « Accès réseau » renommée « Authentification réseau ». Sections repliables dans les listes regroupées. Fenêtre de suivi des tâches (avancement en direct) et journal en direct des équipements MikroTik (capacité `log`).

### VLAN
- VLAN par MAC via FreeRADIUS, multi-VLAN.
- **09/12** : création et modification de VLAN, propagation sélective selon la topologie, nommage cohérent entre routeur et switches, paramètres L3 et DHCP sur MikroTik (interface, pool, serveur, options, DNS), affectation aux zones du pare-feu.

### Wifi
- SSID dédoublonnés, SSID temporaires, adoption des bornes, QR code de connexion.
- **14/12** : listes blanches / noires par SSID et règles communes à tous les SSID (liste d'accès CAPsMAN) ; SSID classés par routeur contrôleur, sections repliables mémorisées.

### Authentification réseau
- Endpoints, utilisateurs réseau, groupes d'accès avec couleur et périmètre.

### Pare-feu
- Règles ordonnées (glisser-déposer, verrouillage), zones, matrice des flux, catalogue de services (groupes de ports), sauvegarde avant application, prévisualisation.
- **15/12** : NAT des routeurs MikroTik (onglet *NAT*) : redirections de port, redirections vers le routeur, masquerade, NAT source fixe ; appliqué avec le pare-feu ; reprise des règles manuelles sans doublon. Listes d'adresses du routeur gérées (onglet *Listes d'adresses*, reprise des listes existantes), dépliables depuis les règles de NAT, utilisables dans les règles de filtrage ; elles remplacent les groupes d'adresses (onglet *Groupes* devenu *Services*). NAT : règles reprises insérées à leur rang (cas du NAS de MainGW masqué par « Local loop », corrigé et appliqué), ordre par glisser-déposer, règle masquée signalée, champ vidé effacé par `unset`.
- **09/12** : blocage de client lié à la MAC, poussé automatiquement sur le routeur (blocage et déblocage) ; les règles de blocage apparaissent dans l'onglet *Zones* (bandeau) et *Règles netManager* (icône), avec un lien depuis la page Clients qui ouvre l'onglet et met les règles en évidence.

### Supervision
- Joignabilité par ping, journal des tâches filtrable et effaçable, audit.
- **15/12** : acquittement des pannes d'équipements hors ligne (exclus de la synthèse jusqu'à leur retour).
- **15/12** : filtre d'enregistrement du journal (réussites automatiques non gardées pour les types choisis, ex. synchronisations).

### Interface
- **23/12** : bulle d'aide et pannes signalées dans BugTrack ([fonctionnalité](../fonctionnalites/aide-suggestions.md)).
- Tri de toutes les listes, thème clair / sombre, version et copyright en pied de page, rafraîchissement automatique des pages concernées.
- **15/12** : touche Échap sur toutes les fenêtres ; noms d'équipements de netManager partout (voisins LLDP / MNDP / CDP connus).
- **11/12** : l'avancement du projet n'est plus affiché dans l'interface (bloc retiré de la page Routeur) ; il n'apparaît que dans cette page.
- **11/12** : ports affichés par leur numéro (nom complet au survol). Sur MikroTik, le nom d'un port est porté par le nom de l'interface (`ether8-<nom>`), et un renommage est suivi dans la base.
- **11/12** : clonage de la configuration d'un trunk sur un autre port (un ou plusieurs ports, tout équipement géré).
- **11/12** : réglage global « Appliquer sans prévisualisation », actif sur toutes les modifications.
- **11/12** : réglage global « Ne pas enregistrer automatiquement la configuration » (switches HP et Netgear), avec le bouton « Enregistrer la config » mis en avant tant que la configuration n’est pas enregistrée.
- **11/12** : modification de port sans relecture complète de l'équipement en fin de tâche (environ 11 s de moins sur un HP 5130).

## En cours
- **Guide utilisateur** : chapitres 0 à 16 rédigés ([docs/utilisateur](../utilisateur/README.md)), PDF régénéré en 0.2.1223. Reste les captures d'écran signalées dans chaque chapitre.
- **Mesure de la lenteur des applications** : les temps (planification, envoi, vérification, enregistrement, synchronisation) sont enregistrés. Reste à mesurer sur la prochaine application réelle pour savoir si l'enregistrement ou la synchronisation dominent.
- **Phase 7 (routeur)** : DNS local ; bande passante à vérifier à l'écran ; reprise des files faites à la main ; écriture des adresses et routes à vérifier à l'écran (fenêtres, confirmation renforcée) ; restauration d'une sauvegarde du pare-feu (priorité basse). Voir [feuille-de-route](feuille-de-route.md).

## Points ouverts
- À vérifier à l'écran (livré le 15/12, contrôlé côté serveur mais pas dans un navigateur) : page publique ajustée à la hauteur d'un écran HD et lisibilité, touche Échap, bouton Copier en HTTP, couleurs des graphiques, bordures de VLAN.
- Firmware MikroTik : la méthode manuelle (paquets de la bibliothèque en TFTP) et la rétrogradation restent à essayer sur un équipement réel.
- Couleurs de VLAN : 11 VLAN sans couleur et plusieurs VLAN de même couleur ; à compléter sur la page VLAN pour que les bordures des ports se distinguent.
- À confirmer : l'application interrompue sur SW-Main (ports 1/0/33 à 47, tâche #25395) a-t-elle été relancée en entier ? Vérifier la configuration du switch.
- Test instable : `test_tftp_threads_released` (`test_firmware.py`) échoue environ une fois sur deux, selon le temps de fin des fils du serveur TFTP ; à rendre déterministe (attente de la fin des fils).
- Documentation : restructurée le 09/12 (voir [docs/README](../README.md)).
