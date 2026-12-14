# Guide utilisateur

Guide destiné aux opérateurs et aux administrateurs qui utilisent netManager au quotidien : chaque écran, chaque action, avec les règles de sécurité à connaître avant de modifier un équipement réel.

Version du guide : 0.2.12141 (14 décembre 2026).

## Chapitres

| # | Chapitre | Fichier |
|---|---|---|
| 0 | Introduction | [00-introduction.md](00-introduction.md) |
| 1 | Premiers pas | [01-premiers-pas.md](01-premiers-pas.md) |
| 2 | Tableau de bord | [02-tableau-de-bord.md](02-tableau-de-bord.md) |
| 3 | Équipements | [03-equipements.md](03-equipements.md) |
| 4 | Ports et PoE | [04-ports-et-poe.md](04-ports-et-poe.md) |
| 5 | Topologie | [05-topologie.md](05-topologie.md) |
| 6 | Clients | [06-clients.md](06-clients.md) |
| 7 | VLAN | [07-vlan.md](07-vlan.md) |
| 8 | Wifi | [08-wifi.md](08-wifi.md) |
| 9 | Authentification réseau | [09-authentification-reseau.md](09-authentification-reseau.md) |
| 10 | Pare-feu | [10-pare-feu.md](10-pare-feu.md) |
| 11 | Routeur | [11-routeur.md](11-routeur.md) |
| 12 | Journal et suivi des tâches | [12-journal-et-suivi.md](12-journal-et-suivi.md) |
| 13 | Paramètres (administrateurs) | [13-parametres.md](13-parametres.md) |
| 14 | Questions fréquentes et dépannage | [14-questions-frequentes.md](14-questions-frequentes.md) |
| 15 | Glossaire | [15-glossaire.md](15-glossaire.md) |

## Version PDF

Le guide complet est fourni en un seul fichier, `netmanager-guide-utilisateur.pdf`, produit par le script [genere-pdf.py](genere-pdf.py) :

```
python docs/utilisateur/genere-pdf.py
```

Prérequis : le paquet Python `markdown` et Microsoft Edge ou Google Chrome (impression PDF en mode sans interface). Le PDF reprend les chapitres dans l'ordre et remplace les liens entre chapitres par des renvois internes.

## Captures d'écran

Les captures se trouvent dans [images/](images/). Chaque chapitre a les siennes : il n'y a plus d'emplacement « Capture à faire ».

Elles sont prises en thème sombre, à double résolution, sur une base de démonstration au réseau entièrement fictif (routeur GW-1, switches SW-CORE, SW-3 et SW-ATELIER, bornes AP-HALL et AP-BUREAUX, adresses en 192.168.x.x). Aucune n'est prise sur le réseau réel. Pour en ajouter une, signaler d'abord son emplacement par une note « Capture à faire » avec le nom du fichier prévu, puis la remplacer par l'image.

## Pour les auteurs

- Un chapitre correspond à un menu de la barre latérale, dans son ordre.
- Décrire ce que l'utilisateur voit et fait, sans répéter le fonctionnement interne : les détails techniques restent dans [../architecture/](../architecture/) et [../fonctionnalites/](../fonctionnalites/).
- Les renvois vers les fiches techniques passent par des liens relatifs, vérifiés par le script de contrôle des liens de la documentation.
- Pas de mot de passe, de clé ni de phrase de passe Wi-Fi dans les captures ni dans le texte.
- Ajouter une ligne au [journal des versions](../suivi/journal-des-versions.md) à chaque modification du guide.
