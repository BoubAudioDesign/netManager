# 14. Questions fréquentes et dépannage

Chaque section commence par le symptôme, puis la cause probable, puis ce qu'il faut faire.

## Je ne peux pas me connecter

- **Cause** : mot de passe erroné, ou plus de dix tentatives dans la minute.
- **Faire** : attendre une minute. Si le compte reste refusé, demandez à un administrateur de vérifier qu'il est actif et que son rôle est correct.

## Une action est absente ou désactivée

- **Cause** : votre rôle ne permet pas l'action, ou l'équipement n'est pas dans votre groupe.
- **Faire** : demandez à un administrateur de vérifier votre rôle et le groupe auquel vous êtes rattaché.

## Un équipement n'apparaît pas

Vérifiez dans l'ordre :

1. **Annonce** : le switch envoie-t-il du LLDP, du MNDP ou du CDP ? Un équipement n'est découvert que s'il annonce sa présence.
2. **Branchement** : est-il branché sur un équipement déjà adopté ? Un équipement branché derrière un switch non adopté est découvert seulement si son adresse MAC est d'un constructeur reconnu.
3. **Délai** : après un branchement, comptez environ une minute. La découverte automatique a lieu toutes les heures ; le bouton **Découvrir** la lance tout de suite.
4. **Ignoré** : l'équipement a-t-il été ignoré auparavant ? Restaurez-le avec **Restaurer**.
5. **Ajout à la main** : si rien n'y fait, utilisez **Ajouter** dans la liste des équipements, ou le bouton **Ajouter** de l'onglet **Voisins** d'un autre équipement.

## Un équipement est « En erreur » ou « Hors ligne »

- **Hors ligne** : l'équipement ne répond pas au ping, ni sur ses ports d'administration. Vérifiez son alimentation et son câble, puis **Synchroniser**.
- **En erreur** : l'équipement répond, mais la collecte échoue. Ouvrez l'historique de la tâche (chapitre 12) pour lire l'erreur. Les causes fréquentes sont un identifiant erroné, un service d'administration désactivé, ou un SNMP non configuré (chapitre 13).

## Une modification est refusée : « confirmation renforcée requise »

- **Cause** : le port est un port montant ou un trunk. Le modifier peut couper l'accès à ce qui se trouve derrière.
- **Faire** : vérifiez qu'il s'agit bien du bon port. Si vous êtes sûr, confirmez la fenêtre « … Appliquer quand même ? ». Si le port est déconnecté, la confirmation n'est pas demandée.

## La modification est « pas appliquée »

- **Cause** : le switch a accepté la commande sans l'appliquer. netManager le détecte à la relecture et annule.
- **Faire** : relisez le port après quelques secondes. Si le problème persiste, regardez le détail de la tâche dans le journal, et lancez une **Synchronisation** de l'équipement.

## Un port est marqué « mise à jour en cours » depuis longtemps

- **Cause** : la tâche est en file (une autre tâche tourne sur le même équipement) ou a échoué.
- **Faire** : ouvrez le **Journal** (chapitre 12). Une tâche en échec y est signalée avec son erreur.

## Un client n'a pas le bon VLAN

- **Cause** : l'appareil est en authentification MAC, et son VLAN vient de RADIUS. Ou le port n'est pas en authentification MAC, et il prend le VLAN du port.
- **Faire** : ouvrez la fiche du client (chapitre 6) : elle signale l'écart. Vérifiez l'enregistrement dans Authentification réseau (chapitre 9). Si le VLAN a changé, redémarrez le port depuis la fiche.

## Les appareils en authentification MAC ne reçoivent pas leur VLAN

- **Cause** : le switch n'a pas les réglages globaux RADIUS (chapitre 9). Sans eux, aucune requête n'est envoyée, et les appareils restent dans le VLAN du port.
- **Faire** : sur la fiche du switch, cliquez sur le bouton orange **Réparer l'auth. MAC**, vérifiez l'aperçu, puis appliquez. Rebranchez ensuite les appareils.

## Un client bloqué sur le pare-feu reste accessible

- **Cause** : la règle vise une adresse IP. Si le client a changé d'adresse, la règle ne s'applique plus. Ou la règle n'a pas été appliquée (**Blocage à appliquer**).
- **Faire** : réservez l'adresse du client (bail DHCP statique), puis vérifiez l'état du blocage dans sa fiche. Si l'état est **Blocage à appliquer**, réessayez depuis la page Pare-feu.

## Une modification de pare-feu n'a pas d'effet

- **Cause** : les règles ont été écrites, mais pas appliquées. Une règle n'agit sur le routeur qu'après **Sauvegarder puis appliquer**.
- **Faire** : ouvrez la page Pare-feu, vérifiez la liste **Modifications à appliquer**, puis appliquez.

## Une alerte « Rien reçu » apparaît sur un port

- **Cause** : le switch émet, mais ne reçoit rien de l'appareil. Câble défectueux, appareil figé ou en veille.
- **Faire** : changez le câble, redémarrez l'appareil. L'alerte disparaît dès que le trafic reprend.
- Une alerte « En veille ? » sur un port à 10 Mb/s est souvent un PC en veille avec réveil réseau. Ce n'est pas forcément une panne.

## Un lien manque sur la carte

- **Cause** : aucun équipement ne signale le lien, et la table MAC ne permet pas de le déduire.
- **Faire** : vérifiez qu'un des deux équipements est adopté et annonce ses voisins (LLDP ou MNDP). Si l'équipement est non géré, ajoutez-le à la main (chapitre 3).

## Une adresse IP affichée est fausse

- **Cause** : l'appareil a changé de VLAN, et une ancienne adresse est encore connue du routeur.
- **Faire** : l'adresse indiquée en orange (⚠) est hors du sous-réseau de son VLAN. Attendez la prochaine collecte, ou lancez **Synchroniser** sur le routeur.

## Mes modifications disparaissent après un redémarrage du switch

- **Cause** : le réglage **Ne pas enregistrer automatiquement la configuration** est actif, et la configuration n'a pas été enregistrée.
- **Faire** : cliquez sur **Enregistrer la config** dans la fiche du switch (bouton coloré). Chapitre 13.

## Les pages ne se mettent pas à jour

- **Faire** : rechargez la page. Vérifiez qu'aucune tâche n'est bloquée dans le journal (chapitre 12).

## Ce que netManager ne fait pas

Voir l'[introduction](00-introduction.md#ce-que-netmanager-ne-fait-pas-pour-linstant).

Pour le détail technique du dépannage (journaux, commandes, procédures), voir la [documentation d'exploitation](../exploitation/depannage.md).

Voir aussi : [Glossaire](15-glossaire.md).
