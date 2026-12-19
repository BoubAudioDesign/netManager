# 0013 — Bande passante : une file simple par politique, sauvegarde avant écriture

Statut : acceptée. Date : 2026-12-19.

## Contexte
Sur MainGW, la gestion du débit tenait dans un arbre de files (`/queue tree`) et des marquages (`/ip firewall mangle`) faits à la main : priorité à la voix, émission de la webradio, plafond de 600 Mbit/s vers le VLAN 30. L'analyse du 19/12 a montré trois défauts :
- une marque mal recopiée (la signalisation SIP visait la marque d'une autre connexion) ;
- le fasttrack contournait les files : seuls 8 % des octets de la voix passaient par leur file ;
- chaque réglage demande plusieurs règles liées entre elles, difficiles à modifier sans erreur.

Le besoin exprimé : limiter ou prioriser, simplement, un client, un groupe de clients, un VLAN ou une interface, avec un débit choisi pour chaque cas.

## Décision
- **Une politique netManager = une file simple** RouterOS (`/queue simple`) :
  - nom `nm-qos-<id>`, commentaire `nm#qos<id> <libellé>` ;
  - cible = adresses (client, groupe, réseau du VLAN) ou une interface ;
  - `dst` = interface WAN de la route par défaut : seul le trafic Internet est concerné ;
  - limites montante / descendante en bit/s (0 = sans limite), priorité haute 1, normale 4, basse 8.
- **Pas de marquage par politique.** Les files simples classent elles-mêmes le trafic par adresse ou interface.
- **Fasttrack** : les cibles sont ajoutées à la liste d'adresses `nm-qos` ou à la liste d'interfaces `nm-qos`. Quatre règles mangle `nm#qos-mark …` marquent leurs connexions `nm-qos`, sans écraser une marque existante. Les règles fasttrack sont restreintes aux connexions non marquées (`connection-mark=no-mark`).
- **Capacité** (facultative) : une file parente `nm-qos` porte le débit réel de la liaison Internet. Les politiques y sont rattachées, et la file `nm-qos-reste` (priorité normale) recueille le reste du trafic des réseaux locaux. Sans capacité, la priorité n'agit pas : elle est refusée.
- **État** : les politiques sont gardées dans `qos_policies`, la capacité dans `devices.qos_down` / `qos_up`. L'image du routeur (`facts.qos`) sert de référence. Une politique est « appliquée », « à appliquer » ou « à réappliquer » selon la file lue sur le routeur, comme en [0012](0012-adresses-et-routes-routeur-maitre.md) : pas de remise en conformité automatique.
- **Files existantes** (arbre, files simples faites à la main) : affichées en lecture seule, jamais modifiées.
- **Sauvegarde avant écriture** : toute tâche qui modifie un routeur (`qos.*`, `internet.*`, `ip.address.*`, `route.*`, `dhcp.lease.*`) enregistre d'abord un export complet de la configuration (`config_exports`). Si l'export échoue, la tâche s'arrête sans rien modifier.

## Conséquences
- Une politique se lit et se modifie sur le routeur sans connaître netManager (nom et commentaire explicites).
- La cible d'un client est son adresse IP du moment. Si son bail DHCP est dynamique et que l'adresse change, la politique passe « à réappliquer ». Réserver l'adresse évite le cas.
- Les files simples et l'arbre existant se cumulent : une connexion peut être limitée par les deux. À terme, les réglages faits à la main peuvent être repris en politiques, puis retirés.
- Exclure du fasttrack les connexions marquées augmente la charge du processeur du routeur, d'autant plus que le débit limité est élevé.
