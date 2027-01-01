# Supervision et journal

Pour les opérateurs. Mis à jour : 2026-12-10 (fenêtre de suivi, journal en direct).

## Supervision
- **Joignabilité** : ping des équipements (repli sur les ports d'administration si le ping est bloqué). Un équipement hors ligne n'est plus interrogé ; seuls ses passages hors ligne et en ligne sont journalisés.
- **Acquittement d'une panne** (opérateurs ; icône cloche barrée à côté de « Hors ligne », dans la liste des équipements et leur panneau) : l'équipement hors ligne ne compte plus comme défaut dans la synthèse du tableau de bord (ex. équipement temporaire débranché). L'acquittement tombe de lui-même dès que l'équipement est revu en ligne : une nouvelle panne sera de nouveau signalée. Annulation par un clic sur « acquitté ». Dans la liste des équipements, les pannes acquittées forment une section à part en bas du tableau, repliable (état gardé dans le navigateur, clé `nm.devices.ackedOpen`). Journalisé (`device.offline_ack`, `device.offline_unack`). Colonnes `devices.offline_ack_at`, `offline_ack_seen_at` (valeur de `last_seen_at` au moment de l'acquittement), `offline_ack_by` ; routes `POST` / `DELETE /devices/{device}/offline-ack`.
- **Temps réel** : sondage SNMP (10 s par défaut, 10 s à 5 min, réglable par équipement) pour l'état des ports, débits, PoE ; traps pour réagir immédiatement. Débits, historique et liaisons : [Trafic](trafic.md).
- **Contrôle de liaison** : port connecté qui ne reçoit rien (ou n'émet rien) depuis 30 secondes (réglable), signalé comme câble suspect ; voir [Ports](ports-poe.md#contrôle-de-liaison-câble-suspect). Chaque nouvelle anomalie est écrite dans le journal du worker ou du sondeur.
- **Tableau de bord** : widgets (équipements en ligne / hors ligne, clients filaires et Wi-Fi, consommation PoE, adoptions en attente, échecs sur 24 h, trafic Internet, bornes, ports les plus chargés, activité récente, et autant de widgets [trafic d'un port ou d'une liaison](trafic.md#widgets-du-tableau-de-bord) que voulu). Chaque utilisateur les réorganise par glisser-déposer, change leur largeur, en retire ou en ajoute (bouton *Personnaliser*) ; la disposition est enregistrée dans son profil et le retour à la disposition par défaut est possible. Des dispositions peuvent être enregistrées sous un nom. Celles d'un administrateur sont partagées avec tous (lecture seule, utilisables comme modèles). Un administrateur peut publier un tableau par un lien sans authentification, pour un écran de contrôle ([décision 0011](../decisions/0011-tableau-de-bord-public-par-lien.md)). Fonctionnement et ajout d'un widget : [interface utilisateur](../architecture/interface-utilisateur.md#tableau-de-bord--widgets).

## Fenêtre de suivi des tâches
- Toute action qui dure plus de 1,5 s (synchronisation, application d'une modification, prévisualisation, export, pare-feu,
  redémarrage de port, adoption, analyse d'un client…) ouvre une fenêtre en bas de l'écran avec l'avancement en direct.
- **Synthèse** : les grandes étapes (connexion, lecture, changements appliqués, vérification, enregistrement, résultat).
  **Détaillé** : en plus, chaque lecture et chaque commande envoyée à l'équipement. Le choix est mémorisé dans le navigateur.
- Une tâche réussie se ferme seule après 4 s, sauf si vous avez cliqué ou fait défiler son journal ; une tâche en échec
  reste affichée avec l'erreur. Fermer la fenêtre ne stoppe pas la tâche. Trois tâches au plus sont affichées à la fois.
- Seules les tâches lancées depuis l'interface sont suivies ; les collectes automatiques ne le sont pas.

## Journal en direct d'un équipement
- Bouton **Journal en direct** sur la fiche d'un équipement (et **Journal** dans son panneau latéral), pour les opérateurs,
  si son plug-in le permet (capacité `log` : MikroTik aujourd'hui).
- S'ouvre dans une nouvelle fenêtre : dernières entrées puis nouvelles lignes toutes les 2 s ; filtre texte, filtre par
  niveau (avertissements, erreurs), pause, téléchargement, effacement de l'affichage (le journal de l'équipement n'est pas modifié).
- Lecture seule. La connexion à l'équipement reste ouverte tant que la fenêtre interroge (fermée 60 s après).

## Journal des tâches
- Liste de toutes les tâches (applications, prévisualisations, collectes), filtrable.
- Effaçable : sélection, échecs seulement, terminées, par équipement.
- **Filtre d'enregistrement** (administrateurs, bouton *Filtre*) : types de tâches dont les **réussites automatiques** ne sont pas gardées (ex. synchronisations, environ 5 000 par jour). Le worker retire la tâche du journal dès sa fin (`worker.not_logged`, réglage `journal_skip_success`). Les échecs et les tâches lancées par un utilisateur sont toujours gardés. Option pour retirer aussi les réussites déjà enregistrées. Le bouton est mis en évidence quand un filtre est actif ; la fenêtre affiche le nombre de réussites automatiques des dernières 24 h par type.
- Pour une application : résultat et erreur éventuelle. Les temps d'exécution (planification, envoi, vérification, enregistrement, synchronisation) sont enregistrés dans le résultat de la tâche (voir [moteur-et-taches](../architecture/moteur-et-taches.md)).

## Audit
- Chaque modification (création, modification, suppression, blocage, application) est journalisée avec l'utilisateur, la cible et les détails. Les secrets sont masqués.
- Les prévisualisations ne sont pas journalisées comme modifications.

Voir aussi : [Moteur et tâches](../architecture/moteur-et-taches.md).
