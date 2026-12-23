# Conventions Python (moteur et plug-ins)

Chemin : `engine/netmanager_engine/` (moteur) et `engine/plugins/<nom>/` (plug-ins).

## Plug-ins
- Un dossier par constructeur : `plugins/<nom>/` avec `manifest.yaml` et `plugin.py`.
- `manifest.yaml` : `name`, `version`, `api_version` (actuellement `1`), `entrypoint: plugin:NomClasse`,
  `vendors`, `match` (`snmp_sysobjectid`, `neighbor_platform`), `transports`, `capabilities`, `options` (JSON Schema).
- Capacités : `ports`, `vlans`, `trunk`, `poe`, `mac_vlan`, `wifi`, `ip`, `dhcp`, `dns`, `firewall`, `qos`, `backup`, `discovery`, `log` (journal de l'équipement lisible en temps réel : méthode `read_log`).
- **Tout nouveau plug-in** : déclarer `log` et implémenter `read_log` dès que l'équipement permet de lire son journal ; sinon le noter dans sa documentation.
- **Tout plug-in à ports clients** : renseigner `oper_up`, `rx_bytes` et `tx_bytes` de chaque port, nécessaires au contrôle de liaison (`linkcheck.py`) et au filtrage des voisins périmés.
- Un plug-in peut avoir plusieurs pilotes (ex. `mikrotik` : bridge ROS 7, CRS1xx, CAPsMAN).
- Le code spécifique à un constructeur reste dans son plug-in : aucune condition « si HP » dans le moteur ou le web.

## Opérations (`ops`)
- Forme : dictionnaire `{"op": "domaine.action", ...paramètres}`, nom en minuscules avec point.
- Opérations existantes : `port.set_access`, `port.set_trunk`, `port.set_admin`, `port.set_description`, `port.set_mac_auth`, `mac_auth.ensure` (réglages globaux seuls) ;
  `poe.set`, `poe.cycle`, `poe.global` ; `vlan.ensure`, `vlan.propagate`, `vlan.l3` ;
  `macvlan.set`, `macvlan.remove`, `macvlan.sync` ; `firewall.sync`, `firewall.order`, `nat.sync`, `nat.order`, `address_list.sync` ;
  `ip.address.set`, `ip.address.remove`, `route.set`, `route.remove`, `dhcp.lease.set`, `dhcp.lease.remove`, `internet.detect.set`, `internet.link.set` (ponctuelles, le routeur reste maître : [décision 0012](../decisions/0012-adresses-et-routes-routeur-maitre.md)) ;
  `qos.policy.set`, `qos.policy.remove`, `qos.capacity.set` (files simples `nm-qos-<id>` : [décision 0013](../decisions/0013-bande-passante-files-simples.md)) ;
  `wifi.ssid.upsert`, `wifi.ssid.delete`, `wifi.ssid.expiry`, `wifi.acl.set`, `capsman.enable`, `cap.enable` ;
  `security.encryption`, `security.passphrase` ; `config.save`, `snmp.configure`.
- Sauvegarde avant écriture : une opération qui modifie un routeur est rattachée à `BACKUP_OPS` (`jobs.py`, préfixes `qos.`, `internet.`, `ip.address.`, `route.`, `dhcp.lease.`). `handle_apply` enregistre alors un export complet avant d'appliquer ; si l'export échoue, la tâche échoue sans rien modifier.
- Une opération nouvelle est ajoutée à `VERIFIED_OPS` (`sdk/cli.py`) si son résultat doit être relu après application.
- Les opérations qui ne concernent qu'un port indépendant (PoE, nom, admin) peuvent être regroupées dans une même session ; voir `batchable()`.

## Avancement des tâches
- Toute étape qui prend du temps signale son avancement avec `progress` (`sdk/progress.py`) : `step` pour les étapes (vue synthétique),
  `info` pour un résultat, `detail` pour les lectures et commandes, `warn` / `error`. Messages en français, courts, sans secret.
- Une nouvelle tâche (`jobs.py`) annonce au moins ses grandes étapes ; le début (connexion) et la fin (« Terminé » / erreur) sont ajoutés automatiquement.
- Les événements ne sont enregistrés que pour les tâches lancées depuis l'interface (`user_id` renseigné) ; les appels hors tâche ne font rien.

## Erreurs
- `PluginError` = message destiné à l'utilisateur, en français. Il déclenche le rollback.
- Une erreur interne inattendue est journalisée ; la tâche passe en `failed` avec un message générique. Elle est aussi signalée à BugTrack par `bugreport.report`, sans message ni valeur ([décision 0014](../decisions/0014-bugtrack-pannes-sans-message.md)).
- Un équipement qui accepte une commande sans l'appliquer est détecté par la relecture (`_verify`) : ne jamais supposer qu'un « OK » du CLI suffit.

## Secrets et sorties
- Les champs dont la clé contient `passphrase`, `password` ou `secret` sont masqués dans le journal et l'audit.
- Ne jamais écrire un secret dans un message d'erreur ou un résultat de tâche.

## Tests
- Fichiers `engine/tests/test_<sujet>.py`, exécutés par `pytest`. Un fichier par plug-in ou fonctionnalité.
- `conftest.py` fournit les faux équipements (`FakeRos`, fausses CLI). Un test de plug-in n'ouvre jamais de connexion réelle.
- Tests de référence : `test_progress.py` (avancement, journal en temps réel), `test_hp.py` (Comware et ProCurve), `test_mikrotik.py`, `test_mac_auth.py`, `test_firewall.py`, `test_snmp.py`.
- Nouvelle opération = au moins un test de `plan` (diff) et un test d'`apply` (sessions envoyées).

## Style
- Types annotés sur les signatures publiques ; `from __future__ import annotations` en tête des nouveaux modules (présent dans la plupart des modules du moteur).
- Pas de module ni de fonction qui n'est appelé nulle part.
