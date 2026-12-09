# 0002 — Modèle « état voulu / état réel »

Statut : acceptée. Date : 2026 (phase 1).

## Contexte
Les équipements sont modifiés aussi à la main. Il faut savoir ce qui est demandé, ce qui est en place, et éviter les erreurs silencieuses.

## Décision
1. L'utilisateur modifie l'**état voulu**, en base.
2. Le plug-in lit l'**état réel**, calcule un **diff**.
3. Prévisualisation, sauvegarde, application, relecture, et **rollback** si un changement n'a pas pris effet.
4. La collecte périodique détecte la **dérive**.

## Conséquences
- Chaque application a une prévisualisation : pas de modification à l'aveugle.
- La relecture coûte du temps (voir [moteur et tâches](../architecture/moteur-et-taches.md)) ; elle est limitée aux opérations qui le demandent (`VERIFIED_OPS`).
- Les modifications manuelles apparaissent comme dérive, sans être écrasées sans prévisualisation.
