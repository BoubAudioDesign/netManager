# Découverte et cartographie

Méthode de découverte reprise à l'identique de l'ancien PLAN.md (version 0.2.1207). Fonctionnement actuel : [inventaire et découverte](../fonctionnalites/inventaire-decouverte.md).


1. Depuis le routeur RB4011 : adresses / routes ⇒ sous-réseaux ; ARP + baux DHCP ⇒ hôtes ;
   MNDP / LLDP / CDP ⇒ voisins.
2. Sonde SNMP de chaque IP ⇒ `sysObjectID` ⇒ sélection du plug-in.
3. Topologie : LLDP des switches + tables MAC (localisation des hôtes par port).
4. Repli : balayage ping / nmap par sous-réseau.
5. Carte interactive (Cytoscape.js), positions mémorisées, vue « face avant » par switch.
