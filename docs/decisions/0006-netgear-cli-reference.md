# 0006 — Netgear S350 : la ligne de commande comme référence, SNMP pour l'état de fonctionnement

Statut : acceptée. Date : 2026-12-10. Complétée par la [décision 0015](0015-netgear-ssh-prioritaire.md) : SSH prioritaire, SNMP facultatif.

## Contexte
Le plug-in `netgear` lisait la configuration des switches S350 (VLAN, appartenance des ports, PVID, nom, PoE) en SNMP et l'écrivait en ligne de commande SSH. Constaté sur SW-Info (GS308T) et SW04 (GS310TP), firmware 1.0.5.12 :
- un port peut avoir pour PVID un VLAN où il est membre taggé (SW-Info g7 : PVID 130, VLAN 1, 2, 10, 130 taggés). netManager ne savait pas exprimer ce cas : en réappliquant le trunk, il passait le VLAN 130 en non taggé ;
- le switch accepte sans aucun message des commandes qu'il n'applique pas (PVID vers un VLAN absent, VLAN inexistant ajouté à un port) : une modification pouvait être annoncée réussie sans l'être ;
- l'état SNMP suit la CLI avec un retard d'environ une seconde, compensé par une attente après chaque écriture ;
- la LLDP-MIB n'est pas exposée en SNMP.

## Décision
- Avec un compte SSH dans l'identifiant, la **configuration est lue en CLI** : `show vlan 1-4094` (appartenance non taggée / taggée de chaque port), `show running-config` (noms de VLAN, PVID, nom des ports, désactivation, PoE coupé), `show lldp neighbor` (voisins).
- **SNMP reste utilisé pour l'état de fonctionnement** : liens, vitesses, compteurs, table MAC, état et puissance PoE, noms des interfaces (identiques à ceux du sondage), sondage temps réel et traps.
- **Écriture en CLI, puis relecture** : avant l'enregistrement, chaque opération est replanifiée sur la configuration relue ; s'il reste un écart, l'application échoue, les changements sont annulés et rien n'est enregistré.
- **Trunk** : un VLAN natif également coché en taggé est gardé taggé (PVID taggé, aucun VLAN non taggé sur le port) ; sinon le natif est non taggé, comme sur les autres plug-ins. Le plug-in l'annonce par `facts.extra.trunk_tagged_pvid`.
- Sans compte SSH (identifiant SNMP seul), l'ancien fonctionnement tout SNMP est conservé.

## Conséquences
- Une collecte ouvre une session SSH (trois commandes d'affichage, quelques secondes avec la pagination « --More-- ») en plus des lectures SNMP.
- Une application relit la configuration deux fois (planification, vérification) : un peu plus lente, mais un échec silencieux du switch est détecté et annulé.
- Les autres plug-ins gardent un natif toujours non taggé ; l'interface explique la différence quand le natif est coché en taggé.

Voir [plug-ins](../architecture/plugins.md), [ports et PoE](../fonctionnalites/ports-poe.md).
