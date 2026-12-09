# Pare-feu

Pour les administrateurs réseau. Mis à jour : 2026-12-09. Disponible pour le routeur MikroTik.

## Principe
netManager gère une liste de **règles ordonnées**, sur le modèle des zones UniFi. Les règles sont écrites dans netManager, puis **appliquées** au routeur après sauvegarde et prévisualisation.

## Ce que fait la fonction
- **Règles** : action (autoriser, bloquer, rejeter, limité), trafic traversant ou vers le routeur, source, destination, protocole, ports. Glisser-déposer pour l'ordre. Verrouillage (admin).
- **Zones** : regroupement de VLAN et de ports ; la zone « Routeur » désigne le routeur lui-même.
- **Matrice des flux** : source × destination, avec une politique par paire de zones :
  - par défaut, autorisé, **limité** (services choisis dans le catalogue), bloqué.
- **Catalogue de services** : éditable (DNS, DHCP, NTP, ping…).
- **Groupes** : d'adresses et de ports.
- **Lecture du routeur** : copie des règles réelles, comparée aux règles netManager.
- **Sauvegarde** des règles avant chaque application ; prévisualisation du diff.
- **Blocage de client** : créé ou retiré depuis la page Clients, il est **appliqué aussitôt** sur le routeur, avec les autres modifications en attente de ce routeur. Il apparaît dans l'onglet *Zones* (bandeau) et dans *Règles netManager* (icône). Voir [clients](clients.md).

## Ordre d'application
Les règles d'état par défaut du routeur sont évaluées d'abord, puis les règles netManager dans leur ordre, puis les politiques de zones.

## Limites
- Pas de NAT (redirections, masquerade) : prévu.
- Pas de restauration en un clic d'une sauvegarde : prévue.
- Autres équipements : le modèle est générique, mais seul MikroTik est branché.
- La règle vise une adresse IP : si le client obtient une autre adresse, le blocage ne le suit pas. Réserver l'adresse (bail statique).

Voir aussi : [Clients](clients.md), [VLAN](vlans.md).
