# 13. Paramètres

Le menu **Paramètres** est réservé aux administrateurs. Il regroupe la configuration de netManager, les comptes et les plug-ins.

> **Capture à faire** : l'onglet **Découverte & collecte**, avec les deux réglages globaux (`images/parametres-general.png`).

Les onglets sont :

| Onglet | Contenu |
|---|---|
| **Découverte & collecte** | Réglages généraux : application sans prévisualisation, enregistrement automatique de la configuration. |
| **Temps réel (SNMP)** | Sondage SNMP des équipements, seuil du contrôle de liaison, configuration SNMP. |
| **Identifiants** | Identifiants de connexion aux équipements. |
| **Utilisateurs** | Comptes netManager : nom, e-mail, rôle, groupe. |
| **Groupes** | Groupes d'équipements, avec leur couleur et leurs membres. |
| **Plug-ins** | Pilotes installés et leur état. |

## Découverte & collecte

Deux réglages importants, désactivés par défaut.

### Appliquer sans prévisualisation

Toutes les modifications partent dès le clic, sans liste de commandes à valider. Le bouton **Prévisualiser** devient **Appliquer**. Cela concerne les ports, les modifications groupées, le PoE, les VLAN, la supervision SNMP, la réparation de l'authentification MAC et le pare-feu.

Restent actifs, même avec ce réglage : la sauvegarde des règles du pare-feu avant application, l'annulation en cas d'échec, et les confirmations des ports montants.

À n'activer que si les opérateurs connaissent bien le réseau.

### Ne pas enregistrer automatiquement la configuration

Normalement, après chaque modification, les switches HP (Comware, ProCurve) et Netgear enregistrent leur configuration de démarrage. C'est l'étape la plus lente d'une application.

Avec ce réglage, cet enregistrement n'est plus fait. Le bouton **Enregistrer la config** de la fiche de l'équipement est alors mis en avant, en couleur. **Attention** : tant qu'on ne clique pas, les changements sont perdus au redémarrage du switch.

Un enregistrement depuis la fiche remet le bouton à l'état normal. Ce réglage n'a pas d'effet sur MikroTik, qui enregistre lui-même chaque modification.

## Temps réel (SNMP)

- **Sondage SNMP** : interroge les équipements toutes les 10 secondes environ, pour l'état des ports, les débits et le PoE. Il alimente aussi la découverte à la connexion d'un port et le nettoyage immédiat d'un port déconnecté.
- **Dernier sondage** : date du dernier passage pour chaque équipement, et son état (**En erreur** en cas d'échec).
- **Seuil du contrôle de liaison** : durée de la fenêtre de comptage, de 10 à 3600 secondes (30 par défaut).
- **Tout reconfigurer** : applique la configuration SNMP à tous les équipements compatibles. Passe par la prévisualisation, sauf si le réglage sans prévisualisation est actif.

Sans SNMP, les informations temps réel ne sont mises à jour qu'à la collecte suivante.

## Identifiants

Un identifiant contient un nom, un mot de passe, et éventuellement une communauté SNMP. Il est rattaché à un ou plusieurs équipements.

- **Nouvel identifiant** : saisie.
- Un champ de mot de passe vide signifie « inchangé » lors d'une modification. Les mots de passe ne sont jamais réaffichés.
- **Générer** : propose un mot de passe aléatoire.

Les identifiants ne figurent pas dans les journaux (chapitre 12).

## Utilisateurs

Chaque compte a :

- un nom et une adresse e-mail ;
- un rôle : **Lecture seule**, **Opérateur** ou **Administrateur** (chapitre 1) ;
- un groupe, qui limite les équipements modifiables (opérateurs).

Les comptes sont listés par section, repliables. **Nouvel utilisateur** crée un compte.

## Groupes

Un groupe a un **nom**, une **couleur** et une liste d'**équipements autorisés**.

- Les opérateurs rattachés à un groupe ne peuvent modifier que les équipements du groupe.
- Les équipements et les clients prennent la couleur de leur groupe, sur la carte et dans les listes.
- **Valeurs par défaut des nouveaux membres** : VLAN et validité proposés quand on enregistre un appareil RADIUS dans ce groupe (chapitre 9).
- **Membres** : la liste des utilisateurs du groupe.

Un groupe sans équipement coché ne limite pas ses membres, avec un avertissement affiché dans le formulaire.

## Plug-ins

Liste des pilotes disponibles : MikroTik, HP Comware, HP ProCurve, Netgear, SNMP générique, avec leur état.

L'installation de plug-ins depuis l'interface n'est pas encore disponible.

## Authentification réseau

Les paramètres RADIUS (VLAN par défaut, secret partagé) se trouvent dans **Authentification réseau → Paramètres RADIUS** (chapitre 9), et non dans cet onglet.

Voir aussi : [Premiers pas](01-premiers-pas.md), [Journal et suivi](12-journal-et-suivi.md).
