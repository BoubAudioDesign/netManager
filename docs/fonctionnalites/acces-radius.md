# Authentification réseau (VLAN par MAC, RADIUS)

Pour les administrateurs réseau. Mis à jour : 2026-12-10 (réglages globaux Comware).

## Principe
Chaque appareil autorisé (adresse MAC) reçoit un VLAN attribué par **FreeRADIUS**, à partir d'une base SQL partagée avec netManager. Règle utilisateur : `MAC (ou préfixe OUI) → VLAN`, avec un VLAN par défaut.

## Mise en œuvre
- HP 5130, HP 2510G, RB4011 : authentification MAC sur le port, VLAN renvoyé par RADIUS (`Tunnel-Private-Group-Id`).
- CRS118 : règles MAC → VLAN dans la puce du switch.
- Multi-VLAN : un port hybride peut accueillir plusieurs appareils, chacun dans son VLAN.

## Réglages globaux du switch (Comware)
L'authentification MAC d'un port ne fonctionne que si le switch a aussi ses réglages globaux : activation globale (`mac-authentication`), schéma RADIUS `netmanager`, domaine `netmanager` (authentification et autorisation `lan-access`) et domaine par défaut de l'authentification MAC (`mac-authentication domain netmanager`). Sans eux, le switch n'envoie aucune requête RADIUS : les appareils restent dans le VLAN du port, sans erreur visible côté RADIUS.

- netManager ajoute ces réglages à la première activation sur un port, puis enregistre la configuration.
- À chaque collecte, le plug-in vérifie qu'ils sont présents dès qu'un port est en authentification MAC. S'il en manque, la fiche de l'équipement affiche un bouton orange **Réparer l'auth. MAC** parmi ses boutons, avec le détail au survol. La prévisualisation s'ouvre dans une fenêtre, puis on applique ; aucun port n'est modifié. Le panneau des ports concernés affiche une icône ⚠ à côté de « Authentification MAC ».
- Cas rencontré le 10/12 sur SW-MAIN-2 : redémarrage du switch alors que l'activation globale, faite hors de netManager, n'avait pas été enregistrée. Tous les ports restaient configurés, mais aucun ne s'authentifiait.
- Après réparation, rebrancher les appareils (ou redémarrer leur port) pour qu'ils s'authentifient et rejoignent leur VLAN.

## Ce que fait la fonction
- **Endpoints** : appareils déclarés, avec groupe et couleur ; sans filtre de groupe, la liste est découpée en sections par groupe, repliables d’un clic sur leur en-tête (Alt + clic : toutes). Le même formulaire s'ouvre depuis la fiche détail d'un client, pré-rempli avec ce que netManager sait du client (voir [Clients](clients.md#enregistrer-ou-vérifier-un-client-dans-authentification-réseau)).
- **Utilisateurs réseau** : comptes d'authentification.
- **Port** : le VLAN actif (attribué) et le VLAN par défaut sont affichés séparément.
- **Changement de VLAN d'un device connecté** : le switch n'interroge RADIUS qu'à la connexion de l'appareil, le nouveau VLAN ne s'applique donc qu'à sa prochaine authentification. Après l'enregistrement (device ou utilisateur), une fenêtre propose de **redémarrer son port** (`EndpointPorts::locate`). Le port est celui où la table MAC voit l'appareil, sinon celui de sa dernière authentification RADIUS acceptée de moins de 24 h (`radius_auth_log` : NAS par adresse ou nom, port d'après le NAS-Port-Id, ex. `slot=1;subslot=0;port=45` → GigabitEthernet1/0/45), s'il est connecté et en authentification MAC. Cas d'origine : A510-IP, branché sur SW-MAIN-3 port 45 une minute avant son passage du VLAN 130 au VLAN 5, pas encore situé par la table MAC ; aucun redémarrage proposé, et un cycle PoE sans effet (appareil alimenté par son bloc secteur) : il est resté en VLAN 130 jusqu'au redémarrage du port.

## Limites
- Un port d'accès n'accepte qu'un VLAN à la fois, sauf en multi-VLAN.
- L'authentification MAC sur un port montant coupe les équipements situés derrière : confirmation renforcée requise.
- Secret RADIUS : saisi dans le réseau et non dans cette documentation ; voir [securite-et-regles](../conventions/securite-et-regles.md).

Voir aussi : [Ports et PoE](ports-poe.md), [VLAN](vlans.md).
