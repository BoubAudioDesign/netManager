# Clients

Pour les opérateurs. Mis à jour : 2026-12-09.

## Ce que fait la fonction
Liste de tous les appareils vus sur le réseau, filaires et Wi-Fi, avec leur adresse IP, leur MAC, leur port ou leur SSID, leur VLAN, le signal et le débit.

- **Groupe** : si l'appareil est déclaré dans *Accès réseau*, son nom et la couleur de son groupe apparaissent.
- **Hors ligne** : un client disparaît de la liste des clients en ligne après 10 minutes sans signal, puis il est purgé automatiquement.
- **Dans la carte** : clic sur un switch → tous les clients découverts, avec le port quand il est connu.

## Actions sur un client
Clic sur la ligne d'un client :
- **Autoriser / retirer l'autorisation** (appareil déclaré dans *Accès réseau*).
- **Couper le port** où il est branché, ou le rétablir (client filaire sur un port d'accès, équipement géré). Même aperçu et confirmation que pour un port.
- **Bloquer sur le pare-feu** : crée une règle de blocage (voir ci-dessous).
- **Retirer de la liste** : il réapparaîtra s'il est revu sur le réseau.

## Blocage pare-feu
- Un routeur peut bloquer le client par **drop** (ignoré) ou **reject** (rejeté), sur le trafic qui traverse le routeur, et optionnellement sur l'accès au routeur lui-même.
- Le blocage est lié à la **MAC** du client. La règle vise son **adresse IP** : réservez-la (bail DHCP statique).
- **Application automatique** : **Bloquer maintenant** et **Supprimer le blocage** poussent aussitôt les règles sur le routeur, sans passer par la page Pare-feu. C'est la même tâche que le bouton « Appliquer » du pare-feu : sauvegarde des règles avant, annulation automatique en cas d'erreur. Il n'y a pas de prévisualisation.
- Si d'autres modifications du pare-feu de ce routeur sont en attente, elles partent en même temps : la fenêtre l'annonce avant le clic.
- Le client affiche :
  - **Blocage en cours** (orange, sablier) : application sur le routeur en attente ou en cours ;
  - **Bloqué** (rouge) : règle appliquée sur le routeur ;
  - **Blocage à appliquer** (orange) : règle créée mais pas appliquée (application en échec) ; réessayer depuis la page Pare-feu.
- La fenêtre du client liste chaque blocage, son état, un lien vers le pare-feu, et **Supprimer le blocage**.
- Un routeur où le client est déjà bloqué ne peut pas être choisi à nouveau.

## Limites
- Un appareil à adresse MAC aléatoire peut changer d'identité : le blocage ne le suit pas.
- Les clients derrière un équipement non géré ont un port approximatif.

Voir aussi : [Pare-feu](pare-feu.md), [Ports et PoE](ports-poe.md), [Accès réseau](acces-radius.md).
