# Moteur et tâches

Mis à jour : 2026-12-09. Code : `engine/netmanager_engine/`.

## Services
| Service | Module | Rôle |
|---|---|---|
| `netmanager-api` | `api.py` | API interne FastAPI, appelée par Laravel |
| `netmanager-worker` | `worker.py`, `jobs.py` | Exécute les tâches `queued` ; 4 en parallèle, une par équipement |
| `netmanager-scheduler` | `scheduler.py` | Collecte périodique, découverte, joignabilité, clients hors ligne, SSID temporaires |
| `netmanager-poller` | `poller.py` | Sondage SNMP (≈ 10 s) : ports, débits, PoE, table MAC |
| `netmanager-traps` | `traps.py` | Récepteur de traps SNMP (UDP 162) |

## Cycle d'une tâche
1. Laravel crée une ligne `net_jobs` en `queued` (`App\Support\Jobs::dispatch`).
2. Le worker la prend (statut `running`) si l'équipement n'a pas déjà une tâche en cours.
3. Le moteur charge le plug-in et exécute l'opération : prévisualisation (`dry_run`) ou application.
4. Résultat écrit dans `result` (dont `changes` et `timings`), statut `done` ou `failed`.
5. Après une application réussie, une **synchronisation** relit l'équipement et met la base à jour : les pages se rafraîchissent d'elles-mêmes.

### Temps mesurés pour une application
Chaque tâche d'application enregistre dans `result.timings` :
- `planification`, `envoi`, `verification`, `enregistrement` (sauvegarde HP) ;
- `synchronisation` (relecture de l'équipement après application) ;
- `sessions` (nombre de sessions envoyées à l'équipement).

Ces valeurs servent à repérer la lenteur : voir [../suivi/avancement.md](../suivi/avancement.md).

## Indicateur « mise à jour en cours »
- `DeviceController::busyPorts()` liste les ports touchés par les tâches `queued` ou `running` (hors prévisualisations).
- L'interface affiche un sablier sur ces ports, et rafraîchit plus souvent tant qu'il en reste.

## Redémarrage du worker
Un redémarrage interrompt les tâches en cours (statut `failed` « Interrompue (redémarrage du worker) »). Ne pas redémarrer pendant une tâche : voir [../conventions/securite-et-regles.md](../conventions/securite-et-regles.md).

## Journaux
```bash
journalctl -u netmanager-worker -f
```
Chaque tâche apparaît avec son numéro : `Tâche #NNNN apply (équipement N)`, puis `→ done` ou `→ failed`.
