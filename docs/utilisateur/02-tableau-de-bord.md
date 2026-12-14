# 2. Tableau de bord

Le tableau de bord est la page d'accueil. Il donne en un coup d'œil l'état du réseau.

## Ce qu'il affiche

- **Équipements** : nombre en ligne et hors ligne. Un équipement hors ligne n'est plus interrogé ; seuls ses passages hors ligne et en ligne sont journalisés.
- **Clients** : nombre de clients filaires et de clients Wi-Fi actuellement en ligne.
- **Consommation PoE** : puissance réellement fournie aux appareils alimentés, pour les switches qui gèrent le PoE.
- **Ports les plus chargés** : les ports dont le débit est le plus élevé, avec la réception (↓) et l'émission (↑). Chaque ligne indique le port et l'équipement.

> **Capture à faire** : le tableau de bord complet, avec ses indicateurs et la liste des ports les plus chargés (`images/tableau-de-bord.png`).

Les indicateurs se mettent à jour avec le sondage temps réel (environ toutes les 10 secondes lorsque SNMP est activé) et après chaque collecte.

## Actions depuis le tableau de bord

- **Gérer** : ouvre la liste des équipements.
- **Journal** : ouvre le journal des tâches (chapitre 12).

## Si les chiffres semblent faux

- Un client qui n'a plus donné signe de vie depuis 10 minutes n'est plus compté comme en ligne.
- Un équipement sans sondage SNMP est mis à jour à la prochaine collecte. Lancez **Synchroniser** depuis sa fiche pour forcer la mise à jour (chapitre 3).
- Si un équipement n'apparaît pas du tout, consultez le chapitre 14.

Voir aussi : [Équipements](03-equipements.md), [Clients](06-clients.md).
