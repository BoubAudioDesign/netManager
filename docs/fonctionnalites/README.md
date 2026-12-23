# Fonctionnalités

Une page par domaine. Chaque page décrit ce que fait la fonction, où la trouver dans l'interface, et ses limites.

| Domaine | Page |
|---|---|
| Inventaire et découverte | [inventaire-decouverte.md](inventaire-decouverte.md) |
| Topologie | [topologie.md](topologie.md) |
| Ports, PoE, configuration de port | [ports-poe.md](ports-poe.md) |
| VLAN (création, propagation, L3, DHCP) | [vlans.md](vlans.md) |
| Clients | [clients.md](clients.md) |
| Wifi et CAPsMAN | [wifi-capsman.md](wifi-capsman.md) |
| Authentification réseau (VLAN par MAC, RADIUS) | [acces-radius.md](acces-radius.md) |
| Pare-feu | [pare-feu.md](pare-feu.md) |
| Routeur : interfaces, adresses IP, routes | [routeur.md](routeur.md) |
| Bande passante : limites et priorités (MikroTik) | [bande-passante.md](bande-passante.md) |
| Groupes et droits | [groupes-droits.md](groupes-droits.md) |
| Supervision et journal | [supervision-journal.md](supervision-journal.md) |
| Trafic : sondage, historique, liaisons, jauges | [trafic.md](trafic.md) |
| Mise à jour du firmware (HP 5130, MikroTik RouterOS, TFTP) | [firmware.md](firmware.md) |
| Aide et suggestions, pannes signalées (BugTrack) | [aide-suggestions.md](aide-suggestions.md) |

## Commun à toutes les listes
- **Tri** : un clic sur un en-tête de colonne trie la liste (croissant, décroissant, puis ordre d'origine). Le tri est mémorisé dans le navigateur.
- **Ordre manuel** : tant qu'aucune colonne n'est triée, les lignes des listes d'objets se réordonnent par glisser-déplacer. Cela concerne les équipements, les clients, les appareils et utilisateurs de l'authentification réseau, les VLAN, les réseaux et bornes Wi-Fi, ainsi que les équipements sondés en SNMP, les identifiants et les comptes dans les paramètres. L'ordre est enregistré pour chaque utilisateur, sur le serveur : il suit l'utilisateur d'un poste à l'autre. Il est repris à l'affichage, y compris dans les onglets et les sections par groupe. Les lignes masquées par un filtre gardent leur place, et un nouvel élément s'ajoute en fin de liste. **Ordre personnalisé · rétablir l'ordre d'origine**, au-dessus du tableau, oublie l'ordre choisi. Les journaux, tâches, voisins et ports gardent leur ordre naturel.
