# Pare-feu

Pour les administrateurs réseau. Mis à jour : 2026-12-15. Disponible pour le routeur MikroTik.

## Principe
netManager gère une liste de **règles ordonnées**, sur le modèle des zones UniFi. Les règles sont écrites dans netManager, puis **appliquées** au routeur après sauvegarde et prévisualisation.

## Ce que fait la fonction
- **Règles** : action (autoriser, bloquer, rejeter, limité), trafic traversant ou vers le routeur, source, destination (toutes, adresse ou **liste d'adresses du routeur**), protocole, ports. Glisser-déposer pour l'ordre. Verrouillage (admin).
- **Zones** : regroupement de VLAN et de ports ; la zone « Routeur » désigne le routeur lui-même.
- **Matrice des flux** : source × destination, avec une politique par paire de zones :
  - par défaut, autorisé, **limité** (services choisis dans le catalogue), bloqué.
- **Catalogue de services** : éditable (DNS, DHCP, NTP, ping…).
- **Services** (groupes de ports) : partagés par tous les routeurs. Les anciens groupes d'adresses sont remplacés par les listes d'adresses du routeur ([décision 0009](../decisions/0009-listes-d-adresses-du-routeur.md)).
- **Lecture du routeur** : copie des règles réelles, comparée aux règles netManager.
- **Sauvegarde** des règles avant chaque application ; prévisualisation du diff.
- **NAT** (onglet *NAT*) : redirections de port (`dst-nat`), redirections vers le routeur (`redirect`), masquerade et NAT source fixe (`src-nat`). Appliqué avec le reste du pare-feu (même prévisualisation, même sauvegarde). Voir [NAT](#nat).
- **Listes d'adresses du routeur** (onglet *Listes d'adresses*) : listes `/ip firewall address-list` utilisées par les règles de NAT et de filtrage (ex. `ProxmoxSRV`). Voir [Listes d'adresses](#listes-dadresses).
- **Blocage de client** : créé ou retiré depuis la page Clients, il est **appliqué aussitôt** sur le routeur, avec les autres modifications en attente de ce routeur. Il apparaît dans l'onglet *Zones* (bandeau) et dans *Règles netManager* (icône). Voir [clients](clients.md).

## Ordre d'application
Les règles d'état par défaut du routeur sont évaluées d'abord, puis les règles netManager dans leur ordre, puis les politiques de zones. L'onglet *Règles netManager* ne liste que les règles spécifiques (son compteur aussi) ; les politiques se consultent, se modifient et se verrouillent depuis la matrice.

## NAT
- **Règles netManager** : type, interface d'entrée (redirections) ou de sortie (NAT source), interface ou liste d'interfaces (`WAN`…), source (adresse ou liste d'adresses du routeur), adresse de destination, protocole et ports, adresse et port de traduction. Ordre réglable, verrouillage (admin). Table `nat_rules`.
- **Sur le routeur**, les règles netManager portent le commentaire `nm#n<id>` et forment un bloc **en fin de chaîne** (`dstnat`, `srcnat`) : les règles existantes (hotspot, par défaut, manuelles) gardent leur priorité et ne sont jamais modifiées. Conséquence : un NAT source précis qui sort par le WAN passe après le masquerade par défaut, qui l'emporte.
- **Reprise d'une règle manuelle** : la section *NAT en place sur le routeur* (dernière lecture) propose **Reprendre** (ou **Tout reprendre**). La règle est copiée dans netManager ; à la prochaine application, la règle du routeur est **modifiée sur place** (commentaire `nm#n<id>`) au lieu d'être recréée, puis rangée dans le bloc netManager. Une règle reprise prend **son rang sur le routeur** parmi les règles netManager (`NatController::placeAdopted`, d'après la dernière lecture), y compris quand elle est reprise après les autres ; avant le 15/12, elle était ajoutée en fin de liste. Reprendre **toutes** les règles manuelles d'une chaîne, dans l'ordre du routeur (**Tout reprendre**), garde l'ordre actuel ; une reprise partielle place la règle après les règles manuelles restantes, ce que signale la prévisualisation (une règle plus générale, comme une boucle locale sur l'adresse publique, peut alors la masquer). Non reprenables : règles dynamiques, du hotspot, journalisées, ou avec un paramètre non géré (ex. `ipsec-policy` du masquerade par défaut).
- **Garde-fous** (interface et moteur) : une redirection demande une interface d'entrée ou une adresse de destination (sinon tout le trafic interne, dont l'accès de netManager à l'API, serait détourné) ; un masquerade demande une interface de sortie ; un port demande TCP et/ou UDP (« TCP+UDP » crée deux règles sur le routeur).
- **Règle masquée** : une icône rouge sur le numéro signale une redirection qu'une redirection plus large placée avant capte en tout ou partie. Exemple : « tout le trafic vers l'IP publique → serveur interne » placée avant « port 5000 → NAS ». L'infobulle nomme la règle en cause. Contrôle fait dans l'interface (protocole, ports, source, interface d'entrée, adresse de destination).
- **Champ vidé** (adresse de destination, port, interface…) : effacé sur le routeur par `unset` (RouterOS refuse une valeur vide : « value of range expects range of ip addresses »), affiché comme tel dans la prévisualisation ; l'annulation remet la valeur précédente. Valable pour toutes les règles du pare-feu (`/ip/firewall/…`).
- **Ordre** : glisser-déposer des règles dans la liste, comme pour les règles de filtrage. Une règle verrouillée ne peut être ni déplacée ni enjambée (contrôlé aussi par `NatController::reorder`). L'icône de règle masquée suit l'ordre en direct. Le nouvel ordre est appliqué au routeur avec le pare-feu (`nat.order`).
- Une interface renommée est suivie dans les règles de NAT comme dans les règles de filtrage.
- Dans la liste des règles, une source « liste d'adresses » se déplie pour afficher ses adresses (version netManager si la liste est gérée, sinon dernière lecture du routeur), avec un lien vers l'onglet *Listes d'adresses*.

## Listes d'adresses
- **Liste gérée** : netManager gère **toutes ses entrées statiques** (adresse IP, réseau, plage ou nom DNS ; commentaire ; activée ou non). Table `address_lists` (`entries` en JSON). Appliquée avec le pare-feu (opération `address_list.sync`, avant les règles qui l'utilisent), avec la même prévisualisation et la même sauvegarde.
- Les **entrées dynamiques** (ajoutées par une règle, avec délai d'expiration, ou résolues depuis un nom DNS) et les listes non gérées ne sont jamais modifiées. Les noms `nm-…` sont réservés à netManager ; les entrées `nm-g<id>` des anciens groupes d'adresses sont retirées à la prochaine application.
- **Reprendre** une liste lue sur le routeur : ses entrées statiques deviennent celles de netManager, sans rien changer sur le routeur. **Ne plus gérer** une liste la laisse telle quelle sur le routeur.
- Le nom d'une liste gérée est fixe : le changer créerait une autre liste sur le routeur, et les règles qui citent l'ancienne ne suivraient pas.
- Un point orange signale une liste gérée différente de la dernière lecture du routeur ; le nombre de règles netManager (NAT et filtrage) qui l'utilisent est affiché.
- **Dans une règle de filtrage**, source ou destination « Liste du routeur » (`src_type` / `dst_type` = `list`, valeur = nom de la liste) : la règle cite la liste par son nom (`src-address-list` / `dst-address-list`). Une liste appartient à un routeur : pour la même liste sur deux routeurs, la créer sur chacun. Dans le tableau des règles, survoler la liste affiche ses adresses ; un clic ouvre l'onglet *Listes d'adresses*.

## Limites
- Pas de restauration en un clic d'une sauvegarde : prévue.
- Autres équipements : le modèle est générique, mais seul MikroTik est branché.
- La règle vise une adresse IP : si le client obtient une autre adresse, le blocage ne le suit pas. Réserver l'adresse (bail statique).

Voir aussi : [Clients](clients.md), [VLAN](vlans.md).
