# Wifi et CAPsMAN

Pour les administrateurs réseau. Mis à jour : 2026-12-09.

## Principe
Les bornes cAP ac tournent sous RouterOS 6 : elles sont pilotées par **CAPsMAN « legacy »** sur le routeur. netManager pilote le contrôleur, pas les bornes.

## Ce que fait la fonction
- **SSID** : liste dédoublonnée, VLAN, sécurité (chiffrement, phrase de passe).
- **SSID temporaires** : début et fin, ou début et durée. Attention : la création déclenche un re-provisionnement, qui coupe brièvement les clients des bornes concernées. Un filet de sécurité sur le routeur supprime le SSID à l'échéance même si netManager est arrêté.
- **Adoption** : une borne détectée mais non gérée apparaît « En attente d'adoption » ; **Adopter** la passe en mode CAP vers le contrôleur.
- **QR code** de connexion : PNG pour écran ou vidéoprojecteur, personnalisable, impression A4 / A3. La phrase de passe n'est jamais écrite dans la documentation ni les journaux.

## Limites
- Pas d'accès aux bornes elles-mêmes : tout passe par le contrôleur.
- Migration vers le nouveau CAPsMAN (RouterOS 7) : prévue, non commencée.

Voir aussi : [Clients](clients.md), [Authentification réseau](acces-radius.md).
