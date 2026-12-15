# 2. Tableau de bord

Le tableau de bord est la page d'accueil. Il donne en un coup d'œil l'état du réseau.

## Ce qu'il affiche

- **Équipements** : nombre en ligne et hors ligne. Un équipement hors ligne n'est plus interrogé ; seuls ses passages hors ligne et en ligne sont journalisés. Une panne **acquittée** (voir chapitre 3) ne compte plus comme hors ligne : la tuile indique alors « Aucun défaut · 1 acquitté ».
- **Clients** : nombre de clients filaires et de clients Wi-Fi actuellement en ligne.
- **Consommation PoE** : puissance réellement fournie aux appareils alimentés, pour les switches qui gèrent le PoE.
- **Ports les plus chargés** : les ports dont le débit est le plus élevé, avec la réception (↓) et l'émission (↑). Chaque ligne indique le port et l'équipement.
- **En attente d'adoption** et **Échecs (24 h)** : équipements découverts à adopter, tâches en échec sur la dernière journée.
- **Trafic Internet** : débit de l'interface WAN du routeur principal, avec choix de la période et zoom (chapitre 16).
- **Bornes wifi** : état de chaque borne et nombre de clients connectés.
- **Activité récente** : les dernières tâches et leur résultat.

Trois widgets supplémentaires s'ajoutent autant de fois que voulu : **Trafic d'un port** et **Trafic d'une liaison** (jauges temps réel et historique, chapitre 16), et **Switch : charge des ports**. Ce dernier dessine la face avant d'un équipement. Chaque prise active contient deux petites jauges verticales (bleu : entrant, vert : sortant) et le pourcentage d'utilisation du sens le plus chargé, rapporté à la vitesse du port. Le pourcentage passe en orange à 80 % et en rouge à 95 %. Le survol d'une prise affiche les débits. Si l'équipement est hors ligne, même acquitté, le widget est teinté de rouge et son sous-titre indique « Hors ligne ». Les valeurs sont relues toutes les 5 secondes. À l'ajout, choisissez le port, la liaison ou l'équipement ; en mode **Personnaliser**, la roue dentée ⚙ du widget permet d'en changer.

Dans les widgets **Switch : charge des ports** et **Ports les plus chargés**, un clic sur un port ouvre son trafic. Le titre de la fenêtre indique ce qui est branché sur le port, avec son adresse IP : équipement voisin, ou client filaire (nom déclaré dans l'authentification réseau, alias ou nom d'hôte). S'il y a plusieurs clients, le titre affiche « +2 », etc., et leur liste figure sous le titre. La fenêtre contient les jauges temps réel et l'historique zoomable (24 heures au départ, autres durées au choix). Depuis cette fenêtre, **Panneau de l'équipement** ouvre la fiche de l'équipement et **Page Trafic** le détail complet.

Chacun de ces éléments est un **widget** : vous choisissez lesquels afficher, dans quel ordre et sur quelle largeur.

## Personnaliser le tableau de bord

1. Cliquez sur **Personnaliser**, en haut à droite. Chaque widget est alors encadré en pointillés.
2. **Déplacer** : faites glisser un widget à l'endroit voulu ; les autres se décalent.
3. **Changer la largeur** : boutons **−** et **+** sur le widget (de 1/6 à pleine largeur pour les indicateurs, de 1/3 à pleine largeur pour les blocs).
4. **Retirer** : bouton **×** sur le widget.
5. **Ajouter** : **Ajouter un widget** affiche ceux qui ne sont pas sur votre tableau de bord ; cliquez sur celui à ajouter.
6. Cliquez sur **Terminer**.

Chaque changement est enregistré aussitôt dans votre profil : vous retrouvez votre disposition sur n'importe quel poste, et elle ne change pas celle des autres utilisateurs. **Par défaut** rétablit la disposition d'origine.

Sur un écran étroit (tablette, téléphone), les widgets s'élargissent automatiquement pour rester lisibles.

> **Capture à faire** : le tableau de bord complet, avec ses indicateurs et la liste des ports les plus chargés (`images/tableau-de-bord.png`).

Les indicateurs se mettent à jour avec le sondage temps réel (environ toutes les 10 secondes lorsque SNMP est activé) et après chaque collecte.

## Tableaux enregistrés et partagés

La liste en haut à gauche choisit le tableau de bord affiché : **Mon tableau de bord**, vos tableaux enregistrés, puis ceux partagés par un administrateur.

- **Enregistrer sous…** enregistre la disposition affichée sous un nom. Vous pouvez ainsi préparer plusieurs vues : salle serveurs, Wi-Fi, liaisons Internet…
- Un tableau créé par un **administrateur** est partagé avec tous les utilisateurs (case à cocher, cochée par défaut).
- Un tableau partagé par un autre est en **lecture seule** : **Personnaliser** n'apparaît pas. **Utiliser comme modèle** copie sa disposition dans votre tableau personnel, que vous pouvez ensuite modifier. **Enregistrer sous…** en fait une copie à votre nom.
- Sur un de vos tableaux, **Personnaliser** modifie ce tableau, et **Réglages** permet de le renommer, de le partager (administrateurs) ou de le supprimer.

## Lien public : écran de contrôle

Un administrateur peut publier un de ses tableaux pour l'afficher en continu sur un écran, sans se connecter :

1. Choisissez le tableau dans la liste, puis **Réglages → Créer un lien public**.
2. **Copier** copie l'adresse, de la forme `http://serveur:8090/d/…`. Ouvrez-la dans le navigateur de l'écran. Le bouton en haut à droite passe en plein écran.
3. La page se rafraîchit seule et affiche la date et l'heure. Elle s'ajuste à l'écran : toute la disposition est réduite pour tenir dans la hauteur de la fenêtre, sans barre de défilement (par exemple un écran HD 1920 × 1080). L'ajustement est recalculé quand la fenêtre change de taille ou passe en plein écran. Ajoutez `?fit=0` à l'adresse pour garder la taille normale, avec défilement. Ajoutez `?theme=dark` ou `?theme=light` à l'adresse pour imposer le thème ; les couleurs des graphiques sont celles du propriétaire du tableau.

Toute personne qui connaît le lien voit ce tableau. Traitez-le comme un mot de passe. **Nouveau lien** remplace l'adresse (l'ancienne ne fonctionne plus) et **Retirer le lien** la désactive. La page publique est en lecture seule et ne montre que les ports et équipements affichés par le tableau. Un clic sur un port (vue switch, ports les plus chargés) ouvre ses jauges et son historique ; on n'y ouvre pas le panneau d'un équipement. Le nom et l'adresse IP des clients branchés n'y figurent que si la case **Afficher les clients** est cochée dans les réglages du tableau (sous le lien public, puis **Enregistrer**). Une petite icône de lien, à côté du nom du tableau, signale qu'il est publié.

## Actions depuis le tableau de bord

- **Gérer** : ouvre la liste des équipements.
- **Journal** : ouvre le journal des tâches (chapitre 12).

## Si les chiffres semblent faux

- Un client qui n'a plus donné signe de vie depuis 10 minutes n'est plus compté comme en ligne.
- Un équipement sans sondage SNMP est mis à jour à la prochaine collecte. Lancez **Synchroniser** depuis sa fiche pour forcer la mise à jour (chapitre 3).
- Si un équipement n'apparaît pas du tout, consultez le chapitre 14.

Voir aussi : [Équipements](03-equipements.md), [Clients](06-clients.md).
