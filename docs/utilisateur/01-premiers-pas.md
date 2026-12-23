# 1. Premiers pas

## Se connecter

1. Ouvrez l'adresse de netManager dans un navigateur récent (Edge, Chrome, Firefox).
2. Saisissez votre identifiant et votre mot de passe, puis **Se connecter**.
3. Après dix tentatives erronées dans la minute, la connexion est temporairement refusée : attendez une minute.

Pour vous déconnecter, cliquez sur l'icône de sortie en haut à droite (« Se déconnecter »).

Votre compte est créé par un administrateur (chapitre 13). Si vous ne parvenez pas à vous connecter, demandez-lui de vérifier que le compte est actif et que son rôle est correct.

## Les rôles

Chaque compte a un rôle, qui détermine ce qu'il peut faire.

| Rôle | Ce qu'il peut faire |
|---|---|
| **Lecture** | Consulter toutes les pages. Aucune modification. |
| **Opérateur** | Consulter, et modifier les équipements de son périmètre (voir ci-dessous). |
| **Administrateur** | Tout, y compris les comptes, les identifiants, les groupes, les plug-ins et les paramètres. |

Un opérateur peut être rattaché à un **groupe**, qui limite les équipements qu'il peut modifier. La consultation n'est jamais restreinte par le groupe. Un administrateur n'est jamais limité.

Lorsqu'une action n'est pas permise, le bouton correspondant est absent ou désactivé. Dans les fiches, les boutons d'action n'apparaissent que pour les rôles qui peuvent agir.

## Organisation de l'écran

- **Barre latérale** (à gauche) : les pages principales. Sur un téléphone ou une tablette étroite, elle se replie derrière le bouton **Menu**.
- **Barre supérieure** : le nom de la page en cours, et à droite le bouton des couleurs (palette), le bouton de thème (clair ou sombre), le bouton de déconnexion et le numéro de version.
- **Fiches latérales** : un clic sur un équipement, un port ou un client ouvre une fiche à droite de l'écran. La flèche « retour » et la croix la ferment, tout comme la touche **Échap**. Plusieurs niveaux peuvent s'enchaîner (par exemple un équipement, puis un client de cet équipement).
- **Fenêtre de suivi** : en bas de l'écran, elle affiche l'avancement des tâches longues (voir chapitre 12).
- **Bulle d'aide « ? »** : en bas à droite, elle sert à signaler un problème, proposer une idée et suivre les réponses. Votre nom et votre adresse e-mail sont transmis avec la demande, que les autres utilisateurs de netManager peuvent lire : n'y écrivez pas de mot de passe. Une pastille rouge signale du nouveau.
- **Touche Échap** : elle ferme la fenêtre ouverte (boîte de dialogue, fiche latérale, menu sur téléphone). Si une boîte de dialogue est ouverte au-dessus d'une fiche, seule la boîte de dialogue se ferme ; un second appui ferme la fiche.

### Thème clair et sombre

Le bouton de thème, en haut à droite, change l'apparence. Le choix est conservé pour votre compte.

### Couleurs des graphiques et jauges

Le bouton palette, à gauche du bouton de thème, ouvre le choix des couleurs :

- **Trafic** : entrant (ou descendant) et sortant (ou montant), pour les courbes et les jauges, et les pics de l'historique.
- **Taux d'utilisation** : normal, élevé, saturé. Les jauges passent à « élevé » à 80 % et à « saturé » à 95 %. Sur la carte, les seuils sont 30 % et 70 %.
- **Face avant des équipements** : couleur des ports selon leur vitesse, et des ports déconnectés.

Chaque changement s'applique tout de suite, aux thèmes clair et sombre, et est conservé pour votre compte. La flèche circulaire à droite d'une couleur la remet à celle du thème. **Tout réinitialiser** reprend toutes les couleurs du thème.

## Les listes

Presque toutes les listes partagent les mêmes règles.

### Trier

Cliquez sur l'en-tête d'une colonne pour trier la liste. Un second clic inverse l'ordre, un troisième revient à l'ordre d'origine. Le tri est mémorisé dans le navigateur.

### Réordonner à la main

Tant qu'aucune colonne n'est triée, vous pouvez glisser-déposer les lignes des listes d'objets (équipements, clients, appareils RADIUS, utilisateurs). L'ordre est propre à chaque utilisateur. Le bouton **Ordre personnalisé · rétablir l'ordre d'origine** rétablit l'ordre d'origine.

### Rechercher et filtrer

La plupart des listes ont une barre de recherche (texte libre) et des filtres (par état, par groupe, par type). Les compteurs à côté des onglets indiquent le nombre d'éléments de chaque catégorie.

### Replier les sections

Dans les listes regroupées par groupe (clients, authentification réseau, comptes des paramètres), chaque section se replie d'un clic sur son en-tête. **Alt + clic** replie ou déplie toutes les sections. L'état est mémorisé. Pendant une recherche, toutes les sections sont dépliées.

## Actualisation automatique

Les pages se rafraîchissent d'elles-mêmes quand une tâche se termine ou quand des données changent. Vous n'avez généralement pas besoin de recharger la page. Le bouton de rafraîchissement du navigateur reste disponible.

Les messages de confirmation (« Port modifié », « Device autorisé ») s'affichent une seule fois, même si la page se rafraîchit.

## Les notifications

Un message de réussite disparaît seul après quelques secondes. Un message d'erreur reste à l'écran jusqu'à ce que vous le fermiez, et explique la cause quand elle est connue.
