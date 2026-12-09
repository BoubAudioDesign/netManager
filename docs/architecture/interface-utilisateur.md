# Interface utilisateur (principes)

Principes de conception repris à l'identique de l'ancien PLAN.md (version 0.2.1207). Pratique de développement : [conventions web](../conventions/code-web.md).


Interface **simple et épurée, dans l'esprit de UniFi Network** :

- **Thème clair / sombre** : bascule manuelle + suivi automatique de la préférence système,
  choix mémorisé par utilisateur.
- **Navigation** : barre latérale compacte à icônes — Tableau de bord, Topologie, Équipements,
  Clients, Wifi, VLAN / Réseaux, Routeur (IP, DHCP, DNS, Firewall, QoS), Journal, Paramètres.
- **Tableau de bord** : tuiles d'état (équipements en ligne / hors ligne, clients filaires / wifi,
  conso PoE totale, alertes), trafic WAN, top consommateurs.
- **Topologie** : carte interactive routeur → switches → bornes → clients, état coloré des liens.
- **Listes** (équipements, clients) : tableaux sobres avec pastilles d'état, recherche et filtres.
- **Panneau latéral de détail** : un clic sur un équipement, un port ou un client ouvre un tiroir
  à droite (vue d'ensemble, ports, configuration, statistiques) sans quitter la page.
- **Vue « face avant » des switches** : ports colorés selon l'état (éteint / 100M / 1G / 10G),
  icône PoE, VLAN au survol ; clic ⇒ configuration du port.
- **Modifications** : formulaires courts, prévisualisation du diff avant application,
  notifications de progression des jobs (toasts).
- Responsive (consultation sur tablette / mobile), en français.
- permettre un tri sur les colonnes des tableaux.

---
