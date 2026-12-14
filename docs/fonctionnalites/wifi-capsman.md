# Wifi et CAPsMAN

Pour les administrateurs réseau. Mis à jour : 2026-12-14.

## Principe
Les bornes cAP ac tournent sous RouterOS 6 : elles sont pilotées par **CAPsMAN « legacy »** sur le routeur. netManager pilote le contrôleur, pas les bornes.

## Ce que fait la fonction
- **SSID** : liste dédoublonnée, VLAN, sécurité (chiffrement, phrase de passe). Les SSID sont classés par routeur contrôleur, une section repliable par routeur ; les sections repliées sont mémorisées dans le navigateur (Alt + clic : toutes).
- **Listes blanches / noires** (colonne « Liste d'accès ») : filtrage par adresse MAC de chaque SSID, dans la liste d'accès CAPsMAN du contrôleur (`/caps-man/access-list`).
  - *Liste blanche* : seuls les appareils listés se connectent, même sur un réseau ouvert (cas de MJC_TV et MJC_DOMO). Une autorisation par MAC, puis une règle générale qui rejette les autres, placée après.
  - *Liste noire* : les appareils listés sont refusés, les autres se connectent.
  - *Règles communes* (en-tête de section du routeur) : appareils autorisés ou refusés sur tous les SSID ; une autorisation commune passe aussi les listes blanches.
  - Ajout par adresse MAC ou en choisissant un appareil connu (appareils déclarés, clients wifi des 30 derniers jours) ; commentaire ; règle désactivable sans la retirer. Prévisualisation puis application (opération `wifi.acl.set`).
  - Le routeur fait foi : la liste est relue à chaque collecte (table `wifi_access_rules`). Les listes déjà présentes sur le routeur sont reconnues, quelle que soit la forme du SSID (`MJC_TV` ou `^MJC_TV$`).
  - Jamais modifiées : les règles avec critères avancés (interface, horaire, signal), signalées dans la fenêtre, et le blocage d'expiration d'un SSID temporaire.
  - Nouvelle règle MAC : placée en tête de liste, ou juste avant la règle générale d'une liste blanche, car la première règle qui s'applique l'emporte. Une autorisation trouvée après la règle générale est remontée.
- **SSID temporaires** : début et fin, ou début et durée. Attention : la création déclenche un re-provisionnement, qui coupe brièvement les clients des bornes concernées. Un filet de sécurité sur le routeur supprime le SSID à l'échéance même si netManager est arrêté.
- **Adoption** : une borne détectée mais non gérée apparaît « En attente d'adoption » ; **Adopter** la passe en mode CAP vers le contrôleur.
- **QR code** de connexion : PNG pour écran ou vidéoprojecteur, personnalisable, impression A4 / A3. La phrase de passe n'est jamais écrite dans la documentation ni les journaux.

## Limites
- Pas d'accès aux bornes elles-mêmes : tout passe par le contrôleur.
- Migration vers le nouveau CAPsMAN (RouterOS 7) : prévue, non commencée.

Voir aussi : [Clients](clients.md), [Authentification réseau](acces-radius.md).
