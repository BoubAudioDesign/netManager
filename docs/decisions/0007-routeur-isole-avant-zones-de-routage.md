# 0007 — Routeur isolé (NAT), en attendant les zones de routage

Statut : acceptée. Date : 2026-12-11.

## Contexte
netManager suppose un seul réseau : un seul jeu de VLAN (`vlans`, numéro unique), une seule couche 3 par VLAN, des clients identifiés par leur adresse MAC et situés sur le port d'un switch. Or GW-BAD-1 est un routeur MikroTik qui fait du NAT (masquerade) : derrière lui se trouve un autre réseau, avec ses propres VLAN qui réutilisent des numéros et des sous-réseaux du réseau principal. Exemples relevés :
- VLAN 1 « ADMIN » en 192.168.90.0/24 côté GW-BAD-1, alors que le VLAN 1 du réseau principal est un autre réseau ;
- VLAN 210 de GW-BAD-1 en 192.168.0.0/24, comme le VLAN 10 de MainGW.

Conséquences constatées :
- couche 3 des VLAN attribuée à GW-BAD-1 ;
- clients du réseau de GW-BAD-1 mêlés à ceux du réseau principal (adresses 192.168.0.x en double) ;
- douze clients rattachés à un équipement (« 192.168.10.2 ») découvert derrière GW-BAD-1 ;
- contrôle de cohérence des adresses IP faussé.

## Décision
- Nouvelle option par équipement, `devices.isolated` (« Isoler ce routeur (NAT) »), réglée **à la main** dans le formulaire de l'équipement, pour un routeur qui n'est pas le routeur principal.
- Le routeur isolé reste géré : collecte de l'équipement et de ses interfaces, pare-feu, journal, sondage.
- Rien de ce qui est derrière lui n'est intégré au reste du réseau :
  - voisins côté réseau local (seuls ceux de l'interface WAN sont gardés), donc ni découverte ni liens de carte de ce côté ;
  - VLAN et couche 3 (aucun VLAN créé ni renommé, `vlans.l3` jamais attribué à ce routeur) ;
  - wifi CAPsMAN ;
  - clients (table MAC, ARP, baux DHCP), en collecte comme au sondage SNMP ;
  - découverte au branchement d'un port.
- Pour les autres équipements, un routeur isolé compte comme non adopté : un switch qui voit ses adresses MAC sur un port garde les clients de ce port, au lieu de compter sur le routeur pour les situer.
- Le routeur isolé est exclu de la propagation des VLAN et du choix du routeur maître d'un VLAN.
- À l'activation, ce qui avait déjà été enregistré est retiré (`RouterIsolation::purge`) :
  - clients situés par ce routeur ou connus seulement par ses baux ;
  - couche 3 des VLAN lue sur ce routeur ;
  - VLAN vus seulement sur lui, sauf le VLAN 1 ;
  - voisins et équipements vus par port.

  Une collecte est ensuite relancée.
- Le NAT est **détecté** sur MikroTik (règles `srcnat` `masquerade` / `src-nat` actives, `facts.extra.nat`) et signalé dans le formulaire, sans isolation automatique : un routeur qui fait du NAT seulement vers Internet (le routeur principal) ne doit pas être isolé.

## Conséquences
- Le réseau derrière un routeur isolé n'est plus visible dans netManager : ni ses clients, ni ses switches, ni ses VLAN. C'est voulu en attendant les zones de routage.
- Désactiver l'isolation fait revenir ces informations à la collecte suivante. Les VLAN supprimés sont recréés, mais leurs réglages saisis dans netManager (couleur, propagation, nom saisi) sont perdus.
- Les équipements déjà découverts derrière le routeur (fiches « En attente » ou « Ignoré ») ne sont pas supprimés automatiquement : à retirer à la main.
- Étape suivante : zones de routage distinctes, voir la [feuille de route](../suivi/feuille-de-route.md#zones-de-routage-distinctes-étape-future).

Voir [inventaire et découverte](../fonctionnalites/inventaire-decouverte.md#routeur-isolé-nat), [modèle de données](../architecture/modele-de-donnees.md).
