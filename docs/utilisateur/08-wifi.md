# 8. Wifi

La page **Wifi** gère les réseaux sans fil (SSID) et les bornes. netManager pilote le **contrôleur CAPsMAN** du routeur, pas les bornes elles-mêmes : les bornes cAP ac tournent sous RouterOS 6 et sont configurées par le contrôleur.

> **Capture à faire** : la liste des SSID, avec un SSID permanent et un SSID temporaire (`images/wifi-ssid.png`).

## Les SSID

La liste présente chaque réseau, sans doublon, avec son VLAN, sa sécurité, sa validité et sa liste d'accès. Les SSID sont classés par **routeur contrôleur** : une section par routeur, avec son nom en en-tête. Un clic sur l'en-tête replie ou déplie la section ; Alt + clic replie ou déplie toutes les sections. Les sections repliées sont mémorisées par le navigateur.

- **Nouveau réseau** : nom (SSID), VLAN (ou aucun, non taggé), sécurité (**Ouvert** ou **WPA2 personnel**) et phrase de passe.
- **Permanent** ou **SSID temporaire** : un SSID temporaire a un début et une fin, ou un début et une durée.
- **Modifier** et **Supprimer** : pour un réseau existant.

> **Attention** : la création ou la modification d'un SSID déclenche un re-provisionnement des bornes concernées. Les clients de ces bornes sont brièvement coupés.

Un **filet de sécurité** sur le routeur supprime un SSID temporaire à son échéance, même si netManager est arrêté.

Les phrases de passe ne sont jamais affichées dans les journaux ni dans cette documentation. Elles sont saisies dans le formulaire, et ne sont pas réaffichées ensuite.

## Listes blanches et listes noires

La colonne **Liste d'accès** indique, pour chaque SSID, le filtrage par adresse MAC en place : **Liste blanche** (avec le nombre d'appareils autorisés), **Liste noire** (avec le nombre d'appareils refusés) ou **Aucune**. Un clic ouvre la fenêtre de gestion.

- **Liste blanche** : seuls les appareils listés peuvent se connecter, même si le réseau est ouvert. C'est le cas de **MJC_TV** : réseau sans mot de passe, réservé aux téléviseurs listés.
- **Liste noire** : les appareils listés sont refusés, tous les autres peuvent se connecter.
- **Aucune** : pas de filtrage. Choisir « Aucune » retire la liste du SSID du routeur.

Dans la fenêtre :

1. Choisissez le type de liste.
2. Ajoutez un appareil : tapez son adresse MAC, ou commencez à taper son nom pour le choisir parmi les appareils connus (appareils déclarés et clients wifi des 30 derniers jours). Un commentaire est facultatif.
3. Pour suspendre un appareil sans le retirer, décochez **Active**. La corbeille le retire de la liste.
4. **Prévisualiser** affiche les modifications prévues sur le routeur, puis **Appliquer** les envoie. Avec le réglage « Appliquer sans prévisualisation », elles sont appliquées directement.

> **Attention** : une liste blanche vide bloque tous les appareils sur ce SSID. La fenêtre le signale.

Les modifications ne coupent pas les autres clients et ne déclenchent pas de re-provisionnement des bornes. Le filtrage s'applique quand l'appareil se connecte : un appareil déjà connecté peut le rester jusqu'à sa prochaine reconnexion.

**Règles communes** : le lien dans l'en-tête de section d'un routeur ouvre les règles valables sur tous ses SSID. Chaque appareil y est **autorisé** ou **refusé**. Un appareil autorisé dans les règles communes passe aussi les listes blanches : la fenêtre d'une liste blanche rappelle ces appareils.

Les règles créées directement sur le routeur avec d'autres critères (interface, horaire, niveau de signal) ne sont pas modifiées par netManager : la fenêtre indique leur nombre.

## Les bornes

Une borne détectée mais non gérée apparaît **En attente d'adoption**. Le bouton **Adopter** la passe en mode CAP vers le contrôleur.

Pour chaque borne, la liste indique le modèle, la version, le contrôleur, l'adresse, le nombre de clients et le raccordement.

## QR code de connexion

Le bouton **QR code** génère un code de connexion pour un SSID :

- au format PNG, pour un écran ou un vidéoprojecteur ;
- personnalisable ;
- imprimable en A4 ou A3.

Le QR code contient la phrase de passe. Ne le diffusez qu'aux personnes autorisées.

## Clients Wi-Fi

Les clients Wi-Fi sont dans la page **Clients**, onglet **Wifi** (chapitre 6). Leur fiche indique le SSID, le signal, les débits et depuis quand ils sont connectés.

## Limites

- Pas d'accès direct aux bornes : tout passe par le contrôleur.
- La migration vers le nouveau CAPsMAN (RouterOS 7) est prévue, mais non commencée.

Voir aussi : [Clients](06-clients.md), [Authentification réseau](09-authentification-reseau.md).
