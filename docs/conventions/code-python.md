# Conventions Python (moteur et plug-ins)

Chemin : `engine/netmanager_engine/` (moteur) et `engine/plugins/<nom>/` (plug-ins).

## Plug-ins
- Un dossier par constructeur : `plugins/<nom>/` avec `manifest.yaml` et `plugin.py`.
- `manifest.yaml` : `name`, `version`, `api_version` (actuellement `1`), `entrypoint: plugin:NomClasse`,
  `vendors`, `match` (`snmp_sysobjectid`, `neighbor_platform`), `transports`, `capabilities`, `options` (JSON Schema).
- Capacités : `ports`, `vlans`, `trunk`, `poe`, `mac_vlan`, `wifi`, `ip`, `dhcp`, `dns`, `firewall`, `qos`, `backup`, `discovery`.
- Un plug-in peut avoir plusieurs pilotes (ex. `mikrotik` : bridge ROS 7, CRS1xx, CAPsMAN).
- Le code spécifique à un constructeur reste dans son plug-in : aucune condition « si HP » dans le moteur ou le web.

## Opérations (`ops`)
- Forme : dictionnaire `{"op": "domaine.action", ...paramètres}`, nom en minuscules avec point.
- Opérations existantes : `port.set_access`, `port.set_trunk`, `port.set_admin`, `port.set_description`, `port.set_mac_auth` ;
  `poe.set`, `poe.cycle`, `poe.global` ; `vlan.ensure`, `vlan.propagate`, `vlan.l3` ;
  `macvlan.set`, `macvlan.remove`, `macvlan.sync` ; `firewall.sync`, `firewall.order` ;
  `wifi.ssid.upsert`, `wifi.ssid.delete`, `wifi.ssid.expiry`, `capsman.enable`, `cap.enable` ;
  `security.encryption`, `security.passphrase` ; `config.save`, `snmp.configure`.
- Une opération nouvelle est ajoutée à `VERIFIED_OPS` (`sdk/cli.py`) si son résultat doit être relu après application.
- Les opérations qui ne concernent qu'un port indépendant (PoE, nom, admin) peuvent être regroupées dans une même session ; voir `batchable()`.

## Erreurs
- `PluginError` = message destiné à l'utilisateur, en français. Il déclenche le rollback.
- Une erreur interne inattendue est journalisée ; la tâche passe en `failed` avec un message générique.
- Un équipement qui accepte une commande sans l'appliquer est détecté par la relecture (`_verify`) : ne jamais supposer qu'un « OK » du CLI suffit.

## Secrets et sorties
- Les champs dont la clé contient `passphrase`, `password` ou `secret` sont masqués dans le journal et l'audit.
- Ne jamais écrire un secret dans un message d'erreur ou un résultat de tâche.

## Tests
- Fichiers `engine/tests/test_<sujet>.py`, exécutés par `pytest`. Un fichier par plug-in ou fonctionnalité.
- `conftest.py` fournit les faux équipements (`FakeRos`, fausses CLI). Un test de plug-in n'ouvre jamais de connexion réelle.
- Tests de référence : `test_hp.py` (Comware et ProCurve), `test_mikrotik.py`, `test_mac_auth.py`, `test_firewall.py`, `test_snmp.py`.
- Nouvelle opération = au moins un test de `plan` (diff) et un test d'`apply` (sessions envoyées).

## Style
- Types annotés sur les signatures publiques ; `from __future__ import annotations` en tête des nouveaux modules (présent dans la plupart des modules du moteur).
- Pas de module ni de fonction qui n'est appelé nulle part.
