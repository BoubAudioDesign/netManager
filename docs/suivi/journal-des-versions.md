# Journal des versions

Format : `0.2.MMDD`, suivi d'un numéro de publication du jour si besoin (voir [conventions générales](../conventions/general.md)).

## 0.2.12091 — 9 décembre 2026
- Pare-feu : blocage de client lié à la MAC, retrait du blocage, affichage dans le pare-feu ; blocage et déblocage poussés automatiquement sur le routeur.
- VLAN : création, modification, propagation sélective, L3 et DHCP MikroTik, nommage cohérent.
- Clients : actions (autoriser, couper le port, bloquer, retirer de la liste).
- Ports : renommage, compteur de lot, indicateur de mise à jour, regroupement des commandes, ordre VLAN / authentification MAC.
- Groupes d'accès : couleur et périmètre ; équipements colorés dans la carte.
- Vérification après application (refus silencieux détecté) ; temps d'application enregistrés.
- Documentation restructurée dans `docs/`.

## 0.2.1207 — 7 décembre 2026
- Support Netgear SNMP, doublons d'équipements, bornes CAPsMAN (commit `230122d`).
- Version précédente : `V0.1207` (`e72b0e7`) ; module HP ajouté (`215efe3`) ; premier commit (`1b3cf9e`).
