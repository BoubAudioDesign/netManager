# 0004 — Analyse des clients avec nmap et sockets bruts pour le worker

Statut : acceptée. Date : 2026-12-10.

## Contexte
La fiche détail d'un client doit donner le plus d'informations possible : système d'exploitation, type d'appareil, uptime, services ouverts. Les sondes Python (connexion TCP, bannières, NetBIOS, mDNS, UPnP, SNMP) ne voient que ce que le client annonce. L'empreinte TCP/IP du système, l'uptime estimé et le scan UDP de nmap demandent des sockets bruts (`CAP_NET_RAW`). Le worker tourne sous l'utilisateur `netmanager`, avec `NoNewPrivileges` : les capacités posées sur le fichier `nmap` (`setcap`) y sont ignorées, et `sudo` y est impossible.

## Décision
- nmap est installé par `install.sh`. Le service `netmanager-worker` reçoit `AmbientCapabilities=CAP_NET_RAW CAP_NET_ADMIN`, avec un `CapabilityBoundingSet` réduit à ces deux capacités. `NoNewPrivileges` est conservé.
- `clientscan.py` lance nmap avec `--privileged` uniquement si `CAP_NET_RAW` est effectif. Sinon, il se replie sur un scan par connexion (`-sT`), sans empreinte du système ni UDP.
- Scripts nmap : uniquement des scripts de lecture de la catégorie « safe » (titres web, certificats, découverte SMB / RDP / NetBIOS / SNMP / UPnP / mDNS, NTP…). Aucune tentative de connexion avec des identifiants, aucun script intrusif.
- L'analyse est lancée à la demande par un opérateur, client par client. Il n'y a pas de balayage automatique du réseau.

## Conséquences
- Le worker peut ouvrir des sockets bruts, et seulement ça : pas d'accès root, pas d'autre capacité.
- Une analyse prend de quelques secondes à 2–3 minutes (client filtré par un pare-feu).
- Les classes DHCP (option 60) lues sur le routeur complètent l'estimation du système, sans aucune sonde.

Voir [moteur et tâches](../architecture/moteur-et-taches.md), [clients](../fonctionnalites/clients.md).
