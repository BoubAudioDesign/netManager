# 12. Journal et suivi des tâches

netManager garde trois traces : la **fenêtre de suivi** pour la tâche en cours, le **journal des tâches** pour l'historique des opérations, et le **journal d'audit** pour qui a modifié quoi. Le **journal en direct** d'un équipement, lui, suit les messages du routeur ou du switch.

## La fenêtre de suivi

Toute action qui dure plus d'une seconde et demie ouvre une fenêtre en bas de l'écran : synchronisation, application d'une modification, prévisualisation, export, pare-feu, redémarrage de port, adoption, analyse d'un client.

> **Capture à faire** : la fenêtre de suivi pendant une application, en vue **Détaillé** (`images/fenetre-suivi.png`).

- **Synthèse** : les grandes étapes (connexion, lecture, changements appliqués, vérification, enregistrement, résultat).
- **Détaillé** : en plus, chaque lecture et chaque commande envoyée à l'équipement. Le choix est mémorisé dans le navigateur.
- Une tâche réussie se ferme seule après 4 secondes, sauf si vous avez cliqué dans la fenêtre ou fait défiler son journal.
- Une tâche en échec reste affichée avec son erreur.
- Fermer la fenêtre n'arrête pas la tâche.
- Trois tâches au plus sont affichées à la fois.

Seules les tâches lancées depuis l'interface sont suivies. Les collectes automatiques ne le sont pas.

Un port ou un équipement touché par une tâche en attente affiche un sablier orange (voir chapitre 4).

## Journal des tâches

Le menu **Journal**, onglet **Tâches**, liste toutes les opérations : applications, prévisualisations, collectes, avec leur équipement, leur utilisateur, leur état et leur durée.

- **Filtres** : tous les équipements ou un seul, tous les états, **En file**, **En cours**, **Terminées**, **Échecs**.
- **Détail** : ouvre le résultat de la tâche, avec l'erreur éventuelle et les temps d'exécution (planification, envoi, vérification, enregistrement, synchronisation). **Données brutes** affiche le contenu technique.
- **Effacer…** : supprime une sélection, les échecs seulement, les tâches terminées, ou celles d'un équipement. Effacer le journal ne touche pas aux équipements.
- **Filtre** (administrateurs) : choisit les tâches automatiques dont les réussites ne sont plus enregistrées, par exemple les **Synchronisations** faites toutes les quelques minutes. Le nombre affiché à côté de chaque type est celui des dernières 24 heures. Les échecs, et les tâches que vous lancez vous-même, restent toujours enregistrés. Une case permet de retirer aussi les réussites déjà présentes. Le bouton est en couleur quand un filtre est actif.

## Audit des modifications

Onglet **Audit des modifications** : chaque création, modification, suppression, blocage et application est enregistré avec :

- l'utilisateur qui l'a faite ;
- la cible (équipement, port, règle, client…) ;
- les détails de la modification.

Les secrets (mots de passe, phrases de passe) sont masqués. Les prévisualisations ne sont pas enregistrées comme des modifications.

## Journal en direct d'un équipement

Sur la fiche d'un équipement, le bouton **Journal en direct** ouvre le journal du routeur ou du switch, si son plug-in le permet (MikroTik aujourd'hui).

- S'ouvre dans une nouvelle fenêtre : les dernières entrées, puis les nouvelles lignes toutes les 2 secondes.
- **Filtre texte** et **filtre par niveau** (avertissements, erreurs).
- **Pause**, **télécharger**, et **effacer l'affichage** (le journal de l'équipement n'est pas modifié).
- Lecture seule.
- La connexion à l'équipement reste ouverte tant que la fenêtre interroge. Elle se ferme 60 secondes après.

## Supervision

Au-delà des tâches, netManager surveille en continu :

- la **joignabilité** des équipements (ping, repli sur les ports d'administration si le ping est bloqué) ; un passage hors ligne ou en ligne est journalisé ;
- l'**état temps réel** des ports, leurs débits et le PoE, par sondage SNMP (environ toutes les 10 secondes) et par traps ;
- le **contrôle de liaison** (câble suspect, chapitre 4).

Voir aussi : [Équipements](03-equipements.md), [Paramètres](13-parametres.md), [Dépannage](14-questions-frequentes.md).
