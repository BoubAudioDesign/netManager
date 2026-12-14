# 9. Authentification réseau

La page **Authentification réseau** (RADIUS) décide quel VLAN reçoit chaque appareil branché sur un port en authentification MAC. Elle s'appuie sur **FreeRADIUS**, dont la base SQL est partagée avec netManager.

> **Capture à faire** : l'onglet **Devices**, avec les sections par groupe et un device désactivé (`images/radius-devices.png`).

## Principe

Chaque appareil autorisé est identifié par son adresse MAC (ou son préfixe constructeur). Il reçoit le VLAN défini pour ce device, ou le **VLAN par défaut** à défaut. Un device inconnu, ou désactivé, n'est pas admis et reste dans le VLAN du port.

## Les onglets

- **Devices** : appareils déclarés, avec leur groupe, leur couleur, leur VLAN et leur validité. Sans filtre de groupe, la liste est découpée en sections repliables.
- **Utilisateurs** : comptes d'authentification réseau, rattachés à un groupe.
- **Journal RADIUS** : les dernières authentifications, avec leur résultat et la date. Les appareils inconnus sont comptés à part.
- **Paramètres RADIUS** (administrateurs) : VLAN par défaut et secret partagé RADIUS.

## Déclarer un appareil

1. Cliquez sur **Autoriser un device**, ou ouvrez un port et cliquez sur **Autoriser (RADIUS)** (chapitre 4).
2. Renseignez l'adresse MAC, le nom, l'emplacement, le groupe et le VLAN attribué. Le choix d'un groupe propose son VLAN et sa validité par défaut.
3. Vérifiez les champs, puis cliquez sur **Enregistrer**.

Il est plus simple de partir d'un client : depuis sa fiche (chapitre 6), **Enregistrer dans Authentification réseau** pré-remplit le formulaire avec ce que netManager sait de l'appareil.

Pour refuser un appareil, utilisez le bouton **Refuser l'accès** de son formulaire.

## Changer le VLAN d'un appareil déjà branché

Le switch ne demande le VLAN à RADIUS qu'au moment où l'appareil se connecte. Un changement de VLAN ne s'applique donc qu'à sa prochaine connexion.

Après l'enregistrement, la fenêtre **Appliquer le nouveau VLAN maintenant ?** propose de redémarrer le port de l'appareil (coupé 5 secondes, puis rallumé). Les autres appareils branchés sur ce port sont indiqués : ils seront coupés aussi. **Plus tard** laisse l'appareil dans son ancien VLAN jusqu'à sa prochaine connexion.

Un **cycle PoE** ne remplace pas ce redémarrage pour un appareil alimenté par son propre bloc secteur : le port reste connecté, et l'appareil n'est pas authentifié à nouveau.

## Authentification MAC sur un port

Un port en authentification MAC doit avoir les réglages nécessaires sur le switch. Pour les switches Comware (HP 5130), netManager vérifie à chaque collecte que ces réglages globaux sont présents :

- l'activation globale de l'authentification MAC ;
- le schéma RADIUS `netmanager` ;
- le domaine `netmanager` (authentification et autorisation `lan-access`) ;
- le domaine par défaut de l'authentification MAC.

Sans eux, le switch n'envoie aucune requête RADIUS : les appareils restent dans le VLAN du port, sans erreur visible. Si un réglage manque, la fiche du switch affiche le bouton orange **Réparer l'auth. MAC**, avec le détail au survol. La réparation s'effectue comme une modification : aperçu, puis application. Aucun port n'est modifié sans votre confirmation.

Le panneau des ports concernés affiche une icône ⚠ à côté de « Authentification MAC ».

Après une réparation, rebranchez les appareils (ou redémarrez leur port) pour qu'ils s'authentifient et rejoignent leur VLAN.

## Multi-VLAN

Un port hybride peut accueillir plusieurs appareils, chacun dans son VLAN. Un port d'accès n'accepte qu'un VLAN à la fois, sauf en multi-VLAN.

## Limites

- L'authentification MAC sur un port montant coupe les équipements situés derrière ce port : confirmation renforcée requise.
- Le secret RADIUS est saisi dans les paramètres et n'apparaît pas dans cette documentation.
- Les switches CRS118 utilisent des règles MAC → VLAN dans leur puce, et non RADIUS.

Voir aussi : [Ports et PoE](04-ports-et-poe.md), [VLAN](07-vlan.md), [Clients](06-clients.md).
