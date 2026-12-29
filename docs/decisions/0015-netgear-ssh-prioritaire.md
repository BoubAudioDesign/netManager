# 0015 — Netgear S350 : SSH prioritaire, SNMP facultatif

Statut : acceptée. Date : 2026-12-29. Complète la [décision 0006](0006-netgear-cli-reference.md).

## Contexte
Un switch neuf (BAD-8-02, GS308T) n'a pu être ni testé ni collecté : SNMP ne répondait pas, et le plug-in `netgear` commençait toujours par SNMP. Il en tirait la connexion, la liste des ports, l'identité et l'état des liens. Avec un compte SSH dans l'identifiant, l'échec SNMP bloquait donc tout, alors que la configuration est lue et écrite en ligne de commande depuis la décision 0006.

Constaté sur GS308T 1.0.5.12 :
- la CLI ne permet pas de configurer SNMP : aucune commande `snmp` en mode configuration, seulement l'interface web ;
- elle donne en revanche :
  - le modèle, la description, le firmware, la MAC, le numéro de série et le temps de fonctionnement, dans l'en-tête de `show running-config` ;
  - l'état et les compteurs d'octets des ports (`show interfaces GigabitEthernet 1-N`) ;
  - la table MAC (`show mac address-table`).

## Décision
- **Avec un compte SSH, la connexion commence par SSH.** S'il échoue, l'erreur indique d'activer SSH sur le switch (interface web : Security → Access → SSH) et de vérifier le compte.
- **SNMP devient facultatif.** S'il ne répond pas, le plug-in passe en **mode SSH seul** et lit tout en ligne de commande :
  - l'identité, à partir de l'en-tête de la configuration ;
  - les ports, d'après les blocs `interface gN` ;
  - l'état et les compteurs des ports ;
  - la table MAC.

  La configuration, les voisins, l'export et les écritures passaient déjà par la ligne de commande.
- **Ce qui manque en mode SSH seul :** la vitesse des liens, l'état et la puissance PoE, le sondage temps réel et les traps.
  - Le plug-in le signale par `facts.extra.snmp = false`, avec le motif dans `facts.extra.snmp_error`.
  - Les cages SFP sont toujours déduites de la description (« … with 2 SFP Ports »).
- **Sans compte SSH** (identifiant SNMP seul), l'ancien fonctionnement tout SNMP est conservé.

## Conséquences
- Un switch neuf se synchronise dès que SSH est activé et le compte renseigné, sans attendre la configuration SNMP.
- L'activation de SNMP (communauté, traps) reste à faire dans l'interface web du switch, si l'on veut la supervision temps réel.
- La collecte en mode SSH seul ajoute une commande (`show interfaces GigabitEthernet 1-N`, quelques secondes avec la pagination) et la lecture de la table MAC en ligne de commande.

Voir [plug-ins](../architecture/plugins.md), [dépannage](../exploitation/depannage.md).
