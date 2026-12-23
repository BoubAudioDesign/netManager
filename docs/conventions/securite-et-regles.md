# Sécurité et règles d'exploitation

## Secrets
- Aucun mot de passe, clé, secret RADIUS ni phrase de passe Wi-Fi dans le dépôt, la documentation, les messages de commit ou les journaux.
- Emplacements : `/etc/netmanager/secrets` (serveur), identifiants chiffrés dans la base (coffre d'identifiants, chiffrement libsodium), clé partagée `NM_SECRET_KEY` (PHP ↔ Python).
- Le compte initial a son mot de passe dans `/etc/netmanager/secrets`, jamais dans la documentation.
- Les identifiants saisis dans l'interface sont masqués dans l'audit.
- Rien de ce qui part vers BugTrack ne contient de message d'erreur, de valeur ni de nom d'équipement ([décision 0014](../decisions/0014-bugtrack-pannes-sans-message.md)). Son secret est dans `/etc/netmanager/secrets`.

## Écritures sur le réseau réel
- Une écriture sur un équipement réel (switch, routeur, borne) n'est lancée qu'avec une autorisation explicite de l'utilisateur pour cette opération précise.
- La lecture (commandes d'affichage, sondage SNMP, collecte) est libre.
- L'analyse d'un client (nmap, scripts « safe » en lecture seule) reste une action à la demande, client par client : pas de balayage automatique du réseau (voir [décision 0004](../decisions/0004-analyse-clients-nmap.md)).
- Toute modification passe par une prévisualisation (`dry_run`), sauf si le réglage global **Appliquer sans prévisualisation** est activé (Paramètres → Général, `settings.skip_preview`). Les garde-fous restent actifs, les règles du pare-feu sont copiées avant application, et un échec déclenche le rollback. L'enregistrement de la configuration de démarrage après application peut aussi être désactivé (`settings.skip_config_save`) : la fiche signale alors la configuration non enregistrée.
- Une opération interrompue doit être relancée par l'utilisateur, pas par l'assistant.

## Accès sans authentification
- Seules les routes `/login` et `/d/{jeton}` (tableau de bord publié, [décision 0011](../decisions/0011-tableau-de-bord-public-par-lien.md)) sont accessibles sans connexion.
- Une route publique est en lecture seule et ne sert que les données de l'objet publié (`Dashboard::scope`). Jamais d'action, de secret ni de nom d'utilisateur.
- Pas de `throttle` sur une route appelée souvent et en parallèle : avec le cache fichier, son compteur peut rester bloqué (voir la [décision 0011](../decisions/0011-tableau-de-bord-public-par-lien.md)).

## Garde-fous de l'interface
- Port montant ou trunk : confirmation renforcée (`force`) avant de modifier ses VLAN ou son authentification MAC.
- Authentification MAC sur un port montant : refusée sans confirmation.
- Verrou sur une règle pare-feu : seul un administrateur le pose ou le retire.

## Déploiement sur le serveur de test
- Serveur : `192.168.130.105`, installation dans `/opt/netmanager`, interface sur le port `8090`.
- Ne pas toucher aux autres services du serveur (ports 80, 8000, 8080 et leurs applications).
- **Jamais de déploiement pendant une tâche** : attendre que `SELECT COUNT(*) FROM net_jobs WHERE status='running'` renvoie `0`.
- Procédure complète et vérifications : [../exploitation/deploiement.md](../exploitation/deploiement.md).

## Données personnelles
- Les noms, adresses e-mail et adresses IP réelles des clients ne sont pas copiés dans la documentation ni dans les exemples.
- Les exemples utilisent des valeurs fictives (`client-01`, `192.0.2.10`, `AA:BB:CC:DD:EE:01`).
