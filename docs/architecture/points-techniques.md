# Points techniques par équipement et fonction

Page de référence, reprise à l'identique de l'ancien PLAN.md (version 0.2.1207). Mis à jour : 2026-12-09 pour le lien vers le reste de la documentation.

Sections : MikroTik, Wifi CAPsMAN, SSID temporaires, VLAN selon la MAC, SNMP, sécurité, découverte des bornes wifi.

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
