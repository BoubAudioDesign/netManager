# 0008 — Mises à jour de firmware : serveur TFTP intégré et file dédiée du worker

Statut : acceptée. Date : 2026-12-14.

## Contexte
Mettre à jour les HP 5130 suppose de leur faire télécharger une image `.ipe` de 70 à 100 Mo. La CLI Comware 7 sait la récupérer en TFTP, FTP ou SFTP. Une mise à jour dure de 10 à 20 minutes, redémarrage compris :
- transfert : environ 200 Ko/s constatés sur SW-MAIN-5, le switch ne négociant pas de grands blocs ;
- décompression : quelques minutes ;
- redémarrage : de 5 à 10 minutes.

Le worker exécute ses tâches dans 4 fils (`NM_WORKERS`). Une mise à jour en occuperait un pendant toute sa durée. Elle pourrait aussi retarder les collectes et modifications des autres équipements.

## Décision
- **Serveur TFTP écrit dans le moteur** (`netmanager_engine/tftp.py`), plutôt qu'un service système comme tftpd-hpa :
  - il compte les octets acquittés, ce qui donne une vraie jauge d'avancement ;
  - il n'écoute (UDP 69) que pendant un transfert autorisé ;
  - il ne sert qu'un fichier, au seul switch concerné, et refuse toute écriture ;
  - aucun port n'est ouvert en permanence sur le serveur.
  
  Il gère les options blksize (plafonnée à 1468 octets), tsize et timeout, ainsi que le bouclage des numéros de bloc au-delà de 65535. Le worker reçoit `CAP_NET_BIND_SERVICE`.
- **File dédiée** : les tâches `firmware_upgrade` et `firmware_reboot` sont réservées par un fil à part du worker (`NM_FIRMWARE_WORKERS`, 2 par défaut). Les fils ordinaires ne les prennent jamais. La règle « une seule tâche à la fois par équipement » s'applique toujours. Les collectes de ce switch attendent donc la fin de la mise à jour.
- **Verrou de configuration** côté web (`Jobs::dispatch`, HTTP 423) : toute tâche autre qu'une lecture est refusée sur un équipement qui a une tâche de firmware en file ou en cours.
- **Jauge générique** : colonne `net_jobs.progress` (libellé, fait / total, pourcentage, texte), écrite par `progress.gauge()` au plus une fois par seconde et affichée par la fenêtre de suivi. Elle est réutilisable par d'autres tâches longues.
- **Commandes interactives** : `NetmikoSession.interact()` lit la sortie au fil de l'eau, répond aux questions `[Y/N]` et accepte la coupure de session au redémarrage.
- Le **redémarrage n'est jamais automatique** : il fait l'objet d'une tâche distincte, lancée par l'opérateur.

## Conséquences
- Un déploiement redémarre le worker et interrompt une mise à jour en cours. La règle « déployer seulement sans tâche en cours » s'applique, et une mise à jour relancée reprend sans refaire ce qui est fait.
- Le serveur doit être joignable en UDP 69 depuis le switch : pare-feu du serveur, et filtrage éventuel entre les deux.
- Les autres plug-ins pourront fournir les mêmes méthodes (`firmware_status`, `firmware_save`, `firmware_fetch`, `firmware_install`, `firmware_delete`, `firmware_reboot`) sans toucher au déroulé.
- Complément (14/12, MikroTik) : RouterOS installe ses paquets au redémarrage et peut les télécharger lui-même. Le plug-in déclare `firmware_kind = "routeros"` et le déroulé est dans `firmware_routeros.py` ; le serveur TFTP intégré et le redémarrage restent communs.

Voir [mise à jour du firmware](../fonctionnalites/firmware.md), [moteur et tâches](../architecture/moteur-et-taches.md).
