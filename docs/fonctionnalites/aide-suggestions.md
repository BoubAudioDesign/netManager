# Aide et suggestions (BugTrack)

Pour les utilisateurs et les administrateurs. Mis à jour : 2026-12-23.

Les demandes et les pannes de netManager sont suivies dans [BugTrack](https://bt.boubaudiodesign.fr), un service commun à plusieurs applications ([décision 0014](../decisions/0014-bugtrack-pannes-sans-message.md)).

## Dans l'interface
- **Bulle « ? »** en bas à droite, une fois connecté, pour tous les rôles : signaler un problème, proposer une idée, suivre les réponses, lire les nouveautés. Une pastille rouge compte les tickets qui ont du nouveau.
- Pas de second compte : netManager transmet le nom et l'adresse e-mail de la personne connectée.
- Toutes les personnes qui ont un compte netManager voient les demandes des autres (réglage « Visibilité » de BugTrack). Ne pas y écrire de mot de passe.
- `/?ticket=12` ouvre la demande 12, après connexion si besoin.
- La bulle passe sous les fiches, les fenêtres et les notifications. Elle est absente du tableau de bord publié par lien, et n'apparaît pas si BugTrack ne répond pas.

## Pannes signalées automatiquement
| Origine | Signalé | Jamais transmis |
|---|---|---|
| Interface (navigateur) | Erreurs JavaScript : message, endroit du code, adresse de la page | Contenu des formulaires |
| Site (Laravel) | Type de l'erreur et endroit du code | Message, valeurs, adresse de la page |
| Moteur (tâches) | Type de l'erreur, endroit du code, type de la tâche | Message, équipement, commandes, configuration |

Une même panne donne un seul ticket, privé, avec un compteur. Un équipement hors ligne, un refus ou un garde-fou n'est pas signalé. Le message complet reste dans le journal de netManager.

## Limites
- Les tickets d'erreur ne disent pas quel équipement est concerné : chercher la tâche en échec dans le [journal](supervision-journal.md).

Configuration : [Installation](../exploitation/installation.md#bugtrack-facultatif).
