# Avancement

Point d'avancement. Mis à jour : 2026-12-09. Version : **0.2.12091** (`VERSION`), publiée le 09/12.

## Réalisé

### Inventaire et découverte
- Découverte depuis le routeur (ARP, DHCP, MNDP / LLDP, CAPsMAN), identification SNMP, fusion des doublons, équipements ignorés restaurables.

### Topologie
- Carte routeur → switches → bornes, positions mémorisées, disposition automatique, liens borne ↔ borne masqués, piles de switches.
- **09/12** : couleur des équipements connus selon leur groupe ; liste des clients dans le panneau d'un switch, avec le port quand il est connu.

### Ports et PoE
- Face avant, ports combo SFP, VLAN par défaut et VLAN actif (authentification MAC), PoE, voisins, configuration de plusieurs ports, rebond de port.
- **09/12** : renommage du port (équipement et netManager), compteur dans les lots, indicateur « mise à jour en cours », rafraîchissement automatique à la fin d'une tâche, regroupement des commandes indépendantes sur un même port, ordre VLAN / authentification MAC corrigé, vérification après application (un refus silencieux est détecté).

### Plug-ins
- `mikrotik` (bridge ROS 7, CRS1xx, CAPsMAN), `comware` (HP 5130), `procurve` (HP 2510G), `netgear` (S350 : SNMP en lecture, SSH en écriture), `snmp` générique.

### Temps réel et configuration
- Sondage SNMP rapide, traps, configuration SNMP depuis l'interface, sauvegarde de la configuration, export pour tous les modules.

### Clients
- Filaires et Wi-Fi, classification, hors ligne après 10 minutes puis purge.
- **09/12** : actions sur un client (autoriser, couper ou rétablir le port, bloquer sur le pare-feu, retirer de la liste) ; état du blocage (appliqué ou à appliquer) ; suppression du blocage.

### VLAN
- VLAN par MAC via FreeRADIUS, multi-VLAN.
- **09/12** : création et modification de VLAN, propagation sélective selon la topologie, nommage cohérent entre routeur et switches, paramètres L3 et DHCP sur MikroTik (interface, pool, serveur, options, DNS), affectation aux zones du pare-feu.

### Wifi
- SSID dédoublonnés, SSID temporaires, adoption des bornes, QR code de connexion.

### Accès réseau
- Endpoints, utilisateurs réseau, groupes d'accès avec couleur et périmètre.

### Pare-feu
- Règles ordonnées (glisser-déposer, verrouillage), zones, matrice des flux, catalogue de services, groupes d'adresses et de ports, sauvegarde avant application, prévisualisation.
- **09/12** : blocage de client lié à la MAC, poussé automatiquement sur le routeur (blocage et déblocage) ; les règles de blocage apparaissent dans l'onglet *Zones* (bandeau) et *Règles netManager* (icône), avec un lien depuis la page Clients qui ouvre l'onglet et met les règles en évidence.

### Supervision
- Joignabilité par ping, journal des tâches filtrable et effaçable, audit.

### Interface
- Tri de toutes les listes, thème clair / sombre, version et copyright en pied de page, rafraîchissement automatique des pages concernées.

## En cours
- **Mesure de la lenteur des applications** : les temps (planification, envoi, vérification, enregistrement, synchronisation) sont enregistrés. Reste à mesurer sur la prochaine application réelle pour savoir si l'enregistrement ou la synchronisation dominent.
- **Phase 7 (routeur)** : NAT, restauration d'une sauvegarde du pare-feu, adresses IP, interfaces VLAN, routes, DHCP par VLAN, baux statiques, DNS local, QoS. Voir [feuille-de-route](feuille-de-route.md).

## Points ouverts
- À confirmer : l'application interrompue sur SW-Main (ports 1/0/33 à 47, tâche #25395) a-t-elle été relancée en entier ? Vérifier la configuration du switch.
- Documentation : restructurée le 09/12 (voir [docs/README](../README.md)).
