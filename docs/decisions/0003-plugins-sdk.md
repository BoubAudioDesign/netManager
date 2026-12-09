# 0003 — Plug-ins avec SDK et contrat versionné

Statut : acceptée. Date : 2026 (phase 1).

## Contexte
Le parc mêle MikroTik (RouterOS 6 et 7), HP (Comware, ProCurve), Netgear et bornes wifi. Chacun a sa propre CLI ou API. L'interface et le moteur ne doivent pas contenir de code propre à un constructeur.

## Décision
- Un plug-in = dossier avec `manifest.yaml` et classe Python ; capacités déclarées (`ports`, `vlans`, `poe`, `firewall`…).
- Un contrat versionné (`SDK_API_VERSION`, `api_version` du manifeste).
- Options spécifiques en JSON Schema : le formulaire est généré, sans code web.
- Un plug-in peut avoir plusieurs pilotes.
- Repli générique SNMP pour tout équipement inconnu.

## Conséquences
- Ajouter un constructeur n'impacte pas l'interface.
- Les opérations sont des dictionnaires `domaine.action` ; un changement de contrat incrémente `api_version`.
- Installation de plug-ins par l'interface : prévue en phase 8, non réalisée.

Voir [plug-ins](../architecture/plugins.md).
