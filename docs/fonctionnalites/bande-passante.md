# Bande passante : limites et priorités sur un routeur MikroTik

Pour les administrateurs du réseau et les développeurs. Mis à jour : 2026-12-19.

Pages voisines : [Routeur](routeur.md), [Clients](clients.md), [VLAN](vlans.md), [Groupes et droits](groupes-droits.md). Décision : [0013](../decisions/0013-bande-passante-files-simples.md).

## Ce que fait la fonction
Une **politique** limite le débit Internet d'une cible, ou lui donne une priorité. Une cible peut être :

| Cible | Rendue sur le routeur par |
|---|---|
| Client | son adresse IP du moment |
| Groupe (authentification réseau) | les adresses IP connues des appareils du groupe ; une seule file partagée par le groupe |
| VLAN routé par ce routeur | le réseau de son interface (ex. `192.168.30.0/24`) |
| Interface du routeur | son nom (l'interface WAN est refusée) |

Chaque politique fixe :
- une limite descendante ↓ et une limite montante ↑, en Mbit/s, choisies librement (vide : sans limite) ;
- une priorité : haute, normale ou basse ;
- un nom affiché (facultatif) ;
- un état : active ou désactivée (la file reste en place, désactivée).

Seul le **trafic Internet** est concerné : le trafic entre réseaux locaux n'est ni limité ni priorisé.

**Capacité Internet** (facultative) : débit réel de la liaison Internet, un peu en dessous de l'abonnement. Elle est nécessaire pour que la **priorité** agisse : le routeur garde alors la main sur la file d'attente, et sert d'abord les cibles prioritaires quand la liaison est saturée. Sans capacité, les limites fonctionnent, mais la priorité est refusée. Elle est aussi refusée sur une cible de type interface.

## Où
- **Routeur → onglet Bande passante** (`/router?tab=qos`) :
  - bouton de capacité Internet ;
  - tableau des politiques : cible et adresses, limites, priorité, débit en cours, état ;
  - repli *Autres files du routeur* : files faites à la main (arbre et files simples), en lecture seule.
- Liens **Limiter / prioriser…** (opérateurs), qui ouvrent l'éditeur prérempli (`/router?tab=qos&new=<type>:<cible>`) :
  - fiche d'un client (section Bail DHCP), sur le routeur principal ;
  - fenêtre d'un VLAN routé (onglet Réseau), sur le routeur qui le route ;
  - fenêtre d'un groupe (Paramètres), sur le routeur principal ;
  - onglet Interfaces du routeur (icône jauge).

  Si la cible a déjà une politique sur ce routeur, celle-ci est reprise.

**État d'une politique**, d'après la file lue sur le routeur à la dernière collecte :
- *Appliquée* ;
- *Désactivée* ;
- *À appliquer* : pas de file sur le routeur ;
- *À réappliquer* : la file ne correspond plus. Cas typiques : adresse du client changée, groupe modifié, file retouchée à la main.

Un triangle orange signale un avertissement : bail dynamique, appareils du groupe sans adresse connue… Une file `nm-qos-<id>` sans politique apparaît *Orpheline* et peut être retirée.

Chaque modification est **prévisualisée** (commandes RouterOS), puis appliquée. Le routeur est relu à la fin.

## Ce qui est appliqué sur l'équipement
**Sauvegarde préalable** : avant toute écriture, la tâche enregistre un export complet de la configuration (Sauvegardes de l'équipement). Si l'export échoue, rien n'est modifié.

**Lecture** (`plugins/mikrotik/qos.py`, classe `Qos`) : `/queue/simple`, `/queue/tree` et les règles fasttrack du pare-feu. Le débit en cours n'est renvoyé que par `print stats`, lu à part. Il date de la dernière collecte.

**Débit en cours, presque en direct** : le sondeur SNMP (`poller.py`, environ toutes les 10 s) lit aussi les compteurs des files du routeur dans le MIB MikroTik (`mtxrQueueSimpleTable` : .8 octets descendants, .9 montants ; `mtxrQueueTreeTable` : .7 octets). Le débit est calculé entre deux relevés et gardé dans `qos_rates`. La page Routeur, rafraîchie toutes les 15 s, l'utilise s'il date de moins d'une minute ; sinon elle affiche le relevé de la dernière collecte. Une infobulle sur la colonne indique la source. Aucune connexion supplémentaire au routeur n'est ouverte. Image dans `devices.facts.qos` :
- `simple`, `tree` ;
- `policies` : files `nm-qos-<id>` indexées par id ;
- `parent` : file de capacité ;
- `fasttrack` : `{rules, excludes_marked}`.

Débits en bit/s.

**Écriture** (classe `QosWriter`, tâche `apply`) :

| Opération | Effet |
|---|---|
| `qos.policy.set` | File simple `nm-qos-<id>`, commentaire `nm#qos<id> <libellé>`, `target` = cibles, `dst` = interface WAN, `max-limit` = montant/descendant, `priority`. Rattachée à la file `nm-qos` si la capacité existe. |
| `qos.policy.remove` | Retire la file et les membres des listes `nm-qos`. Retire aussi les règles de marquage si c'était la dernière politique et qu'il n'y a pas de capacité. |
| `qos.capacity.set` | File parente `nm-qos` (cible = réseaux locaux, `dst` = WAN), file `nm-qos-reste` (priorité normale, placée en dernier), politiques rattachées. `0/0` retire la capacité. |

**Fasttrack** : sans précaution, le fasttrack ferait passer les connexions à côté des files.
- Les cibles sont ajoutées à la liste d'adresses ou à la liste d'interfaces `nm-qos`.
- Les règles mangle `nm#qos-mark src|dst|in|out` marquent leurs connexions `nm-qos` (seulement les connexions non encore marquées).
- Les règles fasttrack reçoivent `connection-mark=no-mark`.

**Garde-fous** :
- Confirmation renforcée : cible sur l'interface WAN, ou limite inférieure à 1 Mbit/s sur une cible qui contient le serveur netManager.
- Refus : priorité sans capacité ; cible mêlant adresses et interface ; interface inconnue.

**Annulation** : si une commande échoue, la tâche remet les éléments précédents.

## Côté site
- Table `qos_policies` : routeur, type et référence de la cible (MAC, id de groupe, id de VLAN, nom d'interface), limites, priorité, active, nom affiché, dernières cibles appliquées.
- Capacité : `devices.qos_down`, `devices.qos_up`.
- `App\Support\QosTargets` traduit une cible en adresses ou en interface, et calcule l'état de la politique d'après `facts.qos`.
- `QosController` : prévisualisation et application. La politique n'est enregistrée qu'à l'application.

Routes (opérateurs) :
- `POST /router/{device}/qos/policies` ;
- `POST /router/{device}/qos/policies/{id}/remove` ;
- `POST /router/{device}/qos/capacity`.

## Limites
- MikroTik seulement ; IPv4 seulement.
- La cible d'un client suit son adresse IP. Si le bail est dynamique et que l'adresse change, la politique passe *À réappliquer*. Réserver l'adresse évite ce cas.
- Les files faites à la main (arbre de files, marquages existants) ne sont pas modifiées. Elles se cumulent avec les politiques de netManager.
- Pas de remise en conformité automatique : une politique *À réappliquer* se réapplique depuis l'éditeur.
- Exclure du fasttrack les connexions marquées augmente la charge du processeur du routeur.

Voir aussi : [Plug-ins](../architecture/plugins.md), [Modèle de données](../architecture/modele-de-donnees.md), [Dépannage](../exploitation/depannage.md).
