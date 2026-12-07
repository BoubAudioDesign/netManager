# netManager — Plan de développement

Application web d'administration réseau (PHP / MariaDB / Python) : découverte, cartographie,
configuration unifiée des équipements via un système de plug-ins.

---

## 1. Parc à gérer

| Équipement | OS | Plug-in | Transport | VLAN par MAC | Priorité |
|---|---|---|---|---|---|
| Routeur MikroTik RB4011iGS+ | RouterOS 7 | `mikrotik` (pilote *bridge*) | API 8729 (TLS) | dot1x / MAC-auth RADIUS | Haute |
| Switch MikroTik CRS118-8P-4S-IN | RouterOS 6 | `mikrotik` (pilote *switch-chip CRS1xx*) | API 8729 | MAC-based VLAN natif | Haute |
| Switch HP 5130 JG937A (48 PoE + 4×10G) | Comware 7 | `comware` | NETCONF + SSH | MAC-auth RADIUS | Haute |
| Switch HP 2510G-24 | ProCurve | `procurve` | SSH + SNMP | MAC-auth RADIUS | Moyenne |
| Bornes MikroTik cAP ac (RBcAPGi-5acD2nD) | RouterOS 6 | via `mikrotik` (CAPsMAN) | via contrôleur | — | Haute |
| Switch 3Com 4500 PWR (3CR17571-91) | Comware 3 | `comware` minimal ou SNMP générique | Telnet/SSH | non prévu | Basse (décommissionnement) |

Plug-in transverse : **SNMP générique** (lecture seule, IF-MIB / BRIDGE-MIB / Q-BRIDGE-MIB / LLDP-MIB),
repli pour tout équipement inconnu.

---

## 2. Architecture

```
            ┌──────── /opt/netmanager (Linux, systemd) ───────┐
 Navigateur │  Apache ─► mod_php (Laravel + Vue 3/Inertia)     │
            │                │                                 │
            │                ▼                                 │
            │            MariaDB ◄──────── FreeRADIUS          │
            │                ▲                                 │
            │                │                                 │
            │  engine (FastAPI) ─ worker(s) ─ scheduler        │
            └────────────────┬─────────────────────────────────┘
                             ▼
             API RouterOS / SSH / Telnet / NETCONF / SNMP
```

- **PHP (Laravel)** : UI, authentification, rôles, validation, audit. Ne parle jamais aux équipements.
- **Python** : `engine` (API interne FastAPI), `worker` (exécution des jobs), `scheduler`
  (collecte périodique, SSID temporaires). Bibliothèques : `librouteros`, `scrapli`/`netmiko`,
  `ncclient`, `pysnmp`, `APScheduler`.
- **MariaDB** : source de vérité ; file de jobs en table (Redis optionnel plus tard).
- **FreeRADIUS** (backend SQL sur MariaDB) : attribution dynamique de VLAN par MAC.
- Cible : Ubuntu/Debian, installation native dans `/opt/netmanager` (`deploy/install.sh`) :
  Apache (site dédié, port 8090), services systemd `netmanager-api|worker|scheduler`.

### Modèle « état voulu / état réel »

1. L'utilisateur modifie l'**état voulu** (modèle unifié en base).
2. Le plug-in lit l'**état réel**, calcule un **diff**.
3. Prévisualisation → sauvegarde de config → application → vérification → rollback si échec.
4. Collecte périodique ⇒ détection de **dérive** (modification manuelle sur un équipement).

### Modèle de données unifié (principales entités)

`Device`, `Credential`, `Interface`, `Vlan`, `VlanMembership` (tagged/untagged), `PoePort`,
`MacVlanRule`, `Neighbor` (LLDP/MNDP), `MacTableEntry`, `WifiSsid`, `TempSsid`,
`IpAddress`, `DhcpServer/Pool`, `DnsSettings`, `FirewallRule`, `Queue`,
`ConfigBackup`, `Job`, `AuditLog`, `InterfaceStats` (agrégées 5 min / heure / jour).

---

## 3. Système de plug-ins

- Paquet Python + `manifest.yaml` (nom, version, version d'API plug-in, règles d'identification
  `sysObjectID`, transports, capacités).
- Une **interface abstraite par capacité** : `Ports`, `Vlans`, `Trunk`, `Poe`, `MacVlan`,
  `Wifi`, `Ip`, `Dhcp`, `Dns`, `Firewall`, `Qos`, `Backup`, `Discovery`.
  L'UI masque automatiquement les fonctions non supportées.
- Options spécifiques déclarées en **JSON Schema** → formulaires générés : aucun code PHP par plug-in.
- Installation via l'UI (zip) : validation du manifeste, compatibilité, rechargement du moteur.
- Un plug-in peut contenir plusieurs **pilotes** (ex. `mikrotik` : *bridge* ROS7, *switch-chip CRS1xx*,
  *capsman-legacy*, plus tard *wifi* ROS7).
- Base commune **Comware** partagée entre HP 5130 (v7) et 3Com 4500 (v3).

---

## 4. Points techniques spécifiques

### MikroTik
- **API binaire RouterOS (8728/8729)** pour tous les MikroTik : compatible v6 et v7
  (l'API REST n'existe qu'en v7.1+).
- **RB4011 (ROS 7)** : bridge VLAN filtering, firewall, simple queues / queue tree, DHCP, DNS.
- **CRS118 (ROS 6)** : VLAN via la puce switch (`/interface ethernet switch vlan`,
  `egress-vlan-tag`, `vlan-mode` par port) ; MAC→VLAN via `/interface ethernet switch mac-based-vlan` ;
  PoE via `/interface ethernet poe`. Passage en ROS 7 possible mais non requis.

### Wifi — CAPsMAN
- Les cAP ac sont en ROS 6 ⇒ **CAPsMAN « legacy » (`/caps-man`)**, contrôleur sur le RB4011
  (paquet *wireless* requis en ROS 7, le RB4011iGS+ n'ayant pas de radio).
- Le plug-in pilote le **contrôleur**, pas les bornes : configurations, datapaths (VLAN),
  security profiles, règles de provisioning.
- Forwarding conseillé : **local-forwarding** avec VLAN taggés sur le lien trunk des cAP.
- Migration future possible vers le nouveau CAPsMAN (`/interface wifi`, paquet `wifi-qcom-ac`
  sur cAP ac en ROS 7) : prévue comme second pilote, sans impact sur le modèle unifié.

### SSID temporaires
- Objet `TempSsid` : SSID, clé, VLAN, bornes/groupes ciblés, début + fin **ou** début + durée.
- Création = configuration CAPsMAN esclave + ajout aux règles de provisioning + re-provisioning.
  ⚠ Le re-provisioning provoque une courte coupure des clients de la borne : à signaler dans l'UI.
- Planification par le `scheduler` Python + **filet de sécurité** : `/system scheduler` posé sur
  le RB4011 qui supprime le SSID à l'échéance même si netManager est arrêté.

### VLAN selon l'adresse MAC
- Règle unique côté utilisateur : `MAC (ou préfixe OUI) → VLAN`, VLAN par défaut / quarantaine.
- Mise en œuvre choisie par le plug-in :
  - HP 5130, HP 2510G, RB4011 : MAC-auth + **FreeRADIUS** (Tunnel-Private-Group-Id).
  - CRS118 : règles **MAC-based VLAN** poussées dans la puce switch.
  - Repli générique (3Com) : polling table MAC → reconfiguration du port (non prioritaire).

### SNMP
- À activer sur tous les switches : **SNMPv3 authPriv** si supporté (HP 5130, 2510G, MikroTik,
  3Com 4500), sinon v2c en lecture seule ; accès restreint à l'IP du serveur netManager.

### Sécurité
- Identifiants chiffrés (libsodium), clé hors base (variable d'environnement / fichier protégé).
- Rôles : lecture / opérateur / administrateur. Journal d'audit de toute modification.
- Sauvegarde automatique de config avant chaque écriture, historique avec diff.
- Garde-fous : impossible de fermer un trunk, le port d'administration ou de retirer le VLAN
  de management depuis l'UI sans confirmation renforcée.

---

## 5. Découverte et cartographie

1. Depuis le routeur RB4011 : adresses / routes ⇒ sous-réseaux ; ARP + baux DHCP ⇒ hôtes ;
   MNDP / LLDP / CDP ⇒ voisins.
2. Sonde SNMP de chaque IP ⇒ `sysObjectID` ⇒ sélection du plug-in.
3. Topologie : LLDP des switches + tables MAC (localisation des hôtes par port).
4. Repli : balayage ping / nmap par sous-réseau.
5. Carte interactive (Cytoscape.js), positions mémorisées, vue « face avant » par switch.

### Découverte des bornes wifi
- **Via CAPsMAN** (RB4011) : `/caps-man remote-cap` ⇒ identité, IP, modèle, n° de série, version,
  état ; `/caps-man interface` ⇒ radios, canaux, SSID diffusés ; `/caps-man registration-table`
  ⇒ clients wifi connectés (MAC, signal, débit, SSID, VLAN).
- **Via MNDP / LLDP** (`/ip neighbor` du routeur et des switches) : détection des cAP **non encore
  gérées** par CAPsMAN (neuves, réinitialisées, en mode autonome).
- **Localisation physique** : LLDP + tables MAC ⇒ switch et port de raccordement de chaque borne ;
  lien automatique avec le **port PoE** qui l'alimente (affichage conso, redémarrage de la borne
  par coupure PoE).
- **Adoption** (dans l'esprit UniFi) : une borne détectée mais non gérée apparaît « En attente
  d'adoption » ; un clic la passe en mode CAP vers le contrôleur (via API avec identifiants par
  défaut ou fournis), avec mise à jour optionnelle de RouterOS.
- Les bornes et leurs clients apparaissent sur la carte (rattachées à leur port de switch).

---

## 6. Interface utilisateur

Interface **simple et épurée, dans l'esprit de UniFi Network** :

- **Thème clair / sombre** : bascule manuelle + suivi automatique de la préférence système,
  choix mémorisé par utilisateur.
- **Navigation** : barre latérale compacte à icônes — Tableau de bord, Topologie, Équipements,
  Clients, Wifi, VLAN / Réseaux, Routeur (IP, DHCP, DNS, Firewall, QoS), Journal, Paramètres.
- **Tableau de bord** : tuiles d'état (équipements en ligne / hors ligne, clients filaires / wifi,
  conso PoE totale, alertes), trafic WAN, top consommateurs.
- **Topologie** : carte interactive routeur → switches → bornes → clients, état coloré des liens.
- **Listes** (équipements, clients) : tableaux sobres avec pastilles d'état, recherche et filtres.
- **Panneau latéral de détail** : un clic sur un équipement, un port ou un client ouvre un tiroir
  à droite (vue d'ensemble, ports, configuration, statistiques) sans quitter la page.
- **Vue « face avant » des switches** : ports colorés selon l'état (éteint / 100M / 1G / 10G),
  icône PoE, VLAN au survol ; clic ⇒ configuration du port.
- **Modifications** : formulaires courts, prévisualisation du diff avant application,
  notifications de progression des jobs (toasts).
- Responsive (consultation sur tablette / mobile), en français.
- permettre un tri sur les colonnes des tableaux.

---

## 7. Phases

| # | Phase | Contenu | Durée indicative* |
|---|---|---|---|
| 0 | Cadrage & labo | Versions firmware, activation SNMP, MikroTik CHR en VM, port/switch de test | 1 sem. |
| 1 | Socle | Docker Compose, Laravel + auth + rôles, schéma MariaDB, engine/worker/scheduler Python, file de jobs, coffre d'identifiants, **SDK plug-in**, plug-in SNMP générique, **coque UI** (navigation, thème clair/sombre, composants de base) | 3–4 sem. |
| 2 | Découverte & carte | Découverte via routeur, identification SNMP, LLDP/MAC, **découverte des bornes wifi (CAPsMAN + MNDP) et de leurs clients**, carte, inventaire | 3 sem. |
| 3 | Lecture seule + dashboard | Plug-ins `mikrotik`, `comware`, `procurve` en lecture ; collecte stats ; tableau de bord unifié des ports ; sauvegardes de config | 3 sem. |
| 4 | Écriture switching | VLAN, trunks, ports d'accès, ouverture/fermeture, PoE ; diff / apply / rollback ; pilotes bridge et CRS1xx | 5–6 sem. |
| 5 | VLAN par MAC | FreeRADIUS + SQL, UI des règles, MAC-based VLAN CRS118 | 2 sem. |
| 6 | Wifi | CAPsMAN legacy (SSID, VLAN, sécurité), **adoption des bornes**, SSID temporaires + scheduler + filet de sécurité | 3 sem. |
| 7 | Routeur | IP / VLAN / DHCP / DNS → firewall (éditeur de règles ordonnées) → QoS / queues | 4–6 sem. |
| 8 | Finalisation | Installation plug-ins via UI, documentation SDK, durcissement, tests | 2 sem. |

\* Estimations pour un développeur seul. **Valeur utilisable dès la fin de la phase 3**
(inventaire, carte, supervision) sans aucun risque d'écriture sur le réseau.

---

## 8. Choix techniques retenus (par défaut, modifiables)

- Laravel 11+ / PHP 8.3, front **Vue 3 + Inertia**, Tailwind (mode sombre par classe `dark`),
  composants **shadcn-vue**, icônes Lucide, carte Cytoscape.js, graphiques ECharts.
- Python 3.12, FastAPI, file de jobs en table MariaDB.
- FreeRADIUS pour l'attribution dynamique de VLAN.
- Option : intégrer Oxidized (sauvegardes) ou LibreNMS (graphes) plutôt que les recoder.

## 9. Restant à préciser

- Confirmer le modèle exact du 3Com (`display version`) et l'échéance de son décommissionnement.
- Versions exactes RouterOS (7.x sur RB4011, 6.x sur CRS118 et cAP).
- Nombre de bornes cAP et topologie (sur quels ports / quel switch).
