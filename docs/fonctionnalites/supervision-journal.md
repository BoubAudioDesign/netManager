# Supervision et journal

Pour les opérateurs. Mis à jour : 2026-12-09.

## Supervision
- **Joignabilité** : ping des équipements (repli sur les ports d'administration si le ping est bloqué). Un équipement hors ligne n'est plus interrogé ; seuls ses passages hors ligne et en ligne sont journalisés.
- **Temps réel** : sondage SNMP (≈ 10 s) pour l'état des ports, débits, PoE ; traps pour réagir immédiatement.
- **Tableau de bord** : équipements en ligne / hors ligne, clients filaires et Wi-Fi, consommation PoE.

## Journal des tâches
- Liste de toutes les tâches (applications, prévisualisations, collectes), filtrable.
- Effaçable : sélection, échecs seulement, terminées, par équipement.
- Pour une application : résultat et erreur éventuelle. Les temps d'exécution (planification, envoi, vérification, enregistrement, synchronisation) sont enregistrés dans le résultat de la tâche (voir [moteur-et-taches](../architecture/moteur-et-taches.md)).

## Audit
- Chaque modification (création, modification, suppression, blocage, application) est journalisée avec l'utilisateur, la cible et les détails. Les secrets sont masqués.
- Les prévisualisations ne sont pas journalisées comme modifications.

Voir aussi : [Moteur et tâches](../architecture/moteur-et-taches.md).
