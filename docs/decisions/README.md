# Décisions

Choix techniques, datés et numérotés. Un fichier par décision. Une décision remplacée est marquée « remplacée par … », jamais réécrite.

| N° | Décision | Statut |
|---|---|---|
| [0001](0001-installation-native.md) | Installation native, sans Docker | Acceptée |
| [0002](0002-etat-voulu-reel.md) | Modèle « état voulu / état réel » | Acceptée |
| [0003](0003-plugins-sdk.md) | Plug-ins avec SDK et contrat versionné | Acceptée |
| [0004](0004-analyse-clients-nmap.md) | Analyse des clients avec nmap, sockets bruts pour le worker | Acceptée |
| [0005](0005-suivi-taches-et-journal-direct.md) | Suivi des tâches en direct, journal des équipements en temps réel | Acceptée |
| [0006](0006-netgear-cli-reference.md) | Netgear S350 : ligne de commande comme référence, SNMP pour l'état de fonctionnement | Acceptée |
| [0007](0007-routeur-isole-avant-zones-de-routage.md) | Routeur isolé (NAT), en attendant les zones de routage | Acceptée |
| [0008](0008-tftp-integre-file-firmware.md) | Mises à jour de firmware : serveur TFTP intégré, file dédiée du worker | Acceptée |
| [0009](0009-listes-d-adresses-du-routeur.md) | Listes d'adresses du routeur à la place des groupes d'adresses | Acceptée |
| [0010](0010-historique-trafic-par-paliers.md) | Historique du trafic par paliers dans MariaDB | Acceptée |
| [0011](0011-tableau-de-bord-public-par-lien.md) | Tableau de bord publié par lien, sans authentification | Acceptée |
| [0012](0012-adresses-et-routes-routeur-maitre.md) | Adresses IP et routes : le routeur reste maître, modifications ponctuelles | Acceptée |
| [0013](0013-bande-passante-files-simples.md) | Bande passante : une file simple par politique, sauvegarde avant écriture sur un routeur | Acceptée |
| [0014](0014-bugtrack-pannes-sans-message.md) | BugTrack : demandes et pannes, sans message d'erreur | Acceptée |
| [0015](0015-netgear-ssh-prioritaire.md) | Netgear S350 : SSH prioritaire, SNMP facultatif | Acceptée |

Gabarit : [../modeles/decision.md](../modeles/decision.md).
