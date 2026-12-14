# netManager — Guide utilisateur

Version du guide : 0.2.12141 (14 décembre 2026). Public : opérateurs et administrateurs du réseau.

netManager centralise la supervision et la configuration d'un réseau : routeur, switches, bornes Wi-Fi, clients connectés, VLAN, authentification des appareils (RADIUS) et pare-feu. Il lit les équipements, affiche leur état, et applique vos modifications sur les équipements réels, après une étape de vérification (sauf si l'administrateur l'a désactivée).

Ce guide décrit chaque écran et chaque action. Il est organisé par menu, dans l'ordre de la barre latérale.

## Comment lire ce guide

| Chapitre | Contenu |
|---|---|
| 1. Premiers pas | Connexion, rôles, organisation de l'écran, listes et tri |
| 2. Tableau de bord | Vue d'ensemble, indicateurs, ports les plus chargés |
| 3. Équipements | Liste, découverte, adoption, fiche d'un équipement, identifiants |
| 4. Ports et PoE | Face avant, configuration d'un port, trunk, PoE, redémarrage, garde-fous |
| 5. Topologie | Carte du réseau, liens, charge, panneau latéral |
| 6. Clients | Liste, fiche détail, analyse réseau, actions, blocage |
| 7. VLAN | Création, propagation, routage, DHCP, déploiement |
| 8. Wifi | SSID, bornes, QR code |
| 9. Authentification réseau | Devices autorisés, utilisateurs, journal RADIUS |
| 10. Pare-feu | Règles, zones, matrice des flux, groupes, sauvegardes |
| 11. Routeur | Vue du routeur principal, interfaces |
| 12. Journal et suivi des tâches | Fenêtre de suivi, journal des tâches, journal en direct, audit |
| 13. Paramètres | Découverte, temps réel, identifiants, utilisateurs, groupes, plug-ins (administrateurs) |
| 14. Questions fréquentes et dépannage | Cas courants et que faire |
| 15. Glossaire | Vocabulaire réseau et vocabulaire netManager |

Conventions utilisées dans le guide :
- **Texte en gras** : un bouton, un onglet ou un libellé tel qu'il apparaît à l'écran.
- « Menu » : l'entrée de la barre latérale gauche.
- « Fiche » : la fenêtre latérale qui s'ouvre quand on clique sur un équipement, un port ou un client.
- Les flèches « → » indiquent un chemin de navigation, par exemple **Paramètres → Général**.

## Ce que netManager ne fait pas (pour l'instant)

- Il ne remplace pas la configuration initiale d'un équipement neuf : l'équipement doit déjà être joignable (adresse IP, identifiants).
- Il ne gère pas les bornes Wi-Fi directement : elles passent par le contrôleur CAPsMAN du routeur.
- Le pare-feu ne gère que les routeurs MikroTik.
- Les zones de routage distinctes (un réseau séparé par routeur) sont prévues mais pas encore disponibles.

## Sécurité, à lire avant toute modification

- Une modification sur un équipement réel est **toujours** un choix explicite de l'utilisateur. Tant que le réglage « Appliquer sans prévisualisation » n'est pas activé, netManager montre d'abord les commandes qui seront envoyées (**Prévisualiser**), puis vous confirmez (**Appliquer**).
- La configuration est enregistrée sur l'équipement après application (sauf si l'administrateur a désactivé cette option ; voir le chapitre 13).
- Un port montant (qui relie un équipement à un autre, ou au routeur) ou un trunk demande une **confirmation renforcée** : le couper peut priver d'accès tout ce qui se trouve derrière. Un port déconnecté ne demande pas cette confirmation : rien n'est branché derrière.
- Les mots de passe, clés et phrases de passe Wi-Fi ne sont jamais affichés dans les journaux ni dans les listes.
- Chaque modification est journalisée avec son auteur (chapitre 12).

Dans la suite du guide, les captures d'écran reproduisent l'interface telle qu'elle était au moment de la rédaction. Les noms d'équipements et les adresses qu'elles montrent sont ceux d'un réseau de test.
