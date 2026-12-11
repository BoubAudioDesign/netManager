# Supervision et journal

Pour les opérateurs. Mis à jour : 2026-12-10 (fenêtre de suivi, journal en direct).

## Supervision
- **Joignabilité** : ping des équipements (repli sur les ports d'administration si le ping est bloqué). Un équipement hors ligne n'est plus interrogé ; seuls ses passages hors ligne et en ligne sont journalisés.
- **Temps réel** : sondage SNMP (≈ 10 s) pour l'état des ports, débits, PoE ; traps pour réagir immédiatement.
- **Contrôle de liaison** : port connecté qui ne reçoit rien (ou n'émet rien) depuis 30 secondes (réglable), signalé comme câble suspect ; voir [Ports](ports-poe.md#contrôle-de-liaison-câble-suspect). Chaque nouvelle anomalie est écrite dans le journal du worker ou du sondeur.
- **Tableau de bord** : équipements en ligne / hors ligne, clients filaires et Wi-Fi, consommation PoE.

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
- Pour une application : résultat et erreur éventuelle. Les temps d'exécution (planification, envoi, vérification, enregistrement, synchronisation) sont enregistrés dans le résultat de la tâche (voir [moteur-et-taches](../architecture/moteur-et-taches.md)).

## Audit
- Chaque modification (création, modification, suppression, blocage, application) est journalisée avec l'utilisateur, la cible et les détails. Les secrets sont masqués.
- Les prévisualisations ne sont pas journalisées comme modifications.

Voir aussi : [Moteur et tâches](../architecture/moteur-et-taches.md).
