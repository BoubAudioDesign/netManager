# Trafic : sondage, historique, liaisons

Mis à jour : 2026-12-15. Code : `engine/netmanager_engine/poller.py`, `engine/netmanager_engine/stats.py`, `web/app/Support/Traffic.php`, `web/app/Http/Controllers/TrafficController.php`, page `web/resources/js/Pages/Traffic/Index.vue`.

## Sondage
- **Intervalle** : 10 s à 5 min. Le réglage global est dans *Paramètres → Temps réel*, 10 s par défaut. Chaque équipement peut avoir son propre intervalle (colonne *Intervalle* du tableau des équipements, `devices.poll_interval`). On peut, par exemple, sonder le cœur de réseau toutes les 10 s et les switches d'accès toutes les minutes.
- **Un point de trafic par sondage** pour chaque interface connectée : ports, mais aussi VLAN, tunnels (WireGuard…), agrégats, bridges. Les interfaces déconnectées ne sont pas enregistrées ; le graphique montre alors une interruption.
- **Équipements sans sondage SNMP** (MikroTik non configurés en SNMP, comme les bornes) : le débit est mesuré à chaque collecte (`poll_interval`, 120 s sur le serveur de test). Une horloge le signale sur les liaisons concernées. Pour un suivi plus fin, activer la supervision SNMP de l'équipement (*Paramètres → Temps réel*) : c'est le cas de MainGW depuis le 15/12 (accès Internet et tunnels WireGuard mesurés toutes les 10 s).

## Historique
Points bruts, puis agrégation par paliers. Plus les données vieillissent, plus la tranche est large, mais elle ne dépasse jamais une heure pendant le premier mois :

| Palier | Contenu | Conservation |
|---|---|---|
| Points bruts | un point par sondage | `stats_raw_hours`, 24 h par défaut (1 à 168 h, *Paramètres → Temps réel*) |
| 5 min | moyenne et pic (maximum) par tranche | 8 jours (la période « 7 j » reste ainsi en tranches de 5 min) |
| 1 heure | moyenne et pic | 90 jours |
| 1 jour | moyenne et pic | 2 ans |

- L'agrégation est faite par le planificateur chaque minute (`stats.maintain`). La tranche en cours est recalculée à chaque passage, ce qui garde les graphiques à jour. Un arrêt du planificateur est rattrapé au redémarrage.
- La purge passe toutes les heures, par lots de 20 000 lignes.
- La moyenne d'une tranche est pondérée par le nombre de points bruts qu'elle contient. Le pic est le plus fort point brut de la tranche.
- Les tranches d'un jour commencent à minuit UTC (1 h ou 2 h, heure de Paris).
- À la mise en place, les 7 jours de points déjà enregistrés (un par minute) ont été agrégés, puis les points bruts de plus de 24 h ont été effacés.

Voir [décision 0010](../decisions/0010-historique-trafic-par-paliers.md).

## Graphique historique
- **Période** : 1 h, 6 h, 24 h, 7 j, 30 j ou 1 an ; **1 h** à l'ouverture de chaque graphique (page Trafic, fiche de port, fenêtre d'un port, widgets).
- **Palier lu** : le plus fin qui couvre encore le début de la période. Les points sont regroupés pour ne pas dépasser environ 800 points (`Traffic::series`). Par exemple, 24 h donnent des points bruts regroupés par 2 min, 7 jours des tranches de 30 min et 1 an des tranches d'un jour. Le pas et le palier sont indiqués au-dessus du graphique.
- **Zoom** :
  - molette, ou curseur sous le graphique ; dans un widget, Ctrl + molette ;
  - glisser pour se déplacer ;
  - une fenêtre nettement plus étroite est rechargée au palier le plus fin disponible (des points bruts pour les dernières 24 h) ; on peut zoomer de 1 an jusqu'à quelques minutes ;
  - le bouton qui affiche la fenêtre zoomée revient à la période choisie.
- **Courbes** : moyenne entrante et sortante. Les pics se montrent depuis la légende (masqués par défaut).
- La période glissante se met à jour toutes les 30 s.

## Jauges temps réel
- Une jauge pour chaque sens : la valeur du dernier sondage, rapportée à la vitesse négociée du port, ou à la capacité de la liaison si elle est renseignée.
- La jauge passe en orange au-delà de 80 % et en rouge au-delà de 95 %. Sans maximum connu (VLAN, tunnel sans capacité), seule la valeur est affichée.
- Les valeurs sont relues toutes les 5 s (`GET /traffic/live`). Toutes les jauges et tous les widgets de la page partagent un seul appel.
- Le panneau d'un port affiche ses jauges et, au choix, son historique (bouton *Historique*, choix mémorisé dans le navigateur).

## Page Trafic
- **Liaisons** : interfaces suivies, nommées et typées (trunk, Internet, VPN, autre ; table `monitored_links`). Chaque carte montre ses jauges. Un clic sur la carte ouvre l'historique.
  - **Ajout** (opérateurs) : à partir des suggestions, ou en choisissant l'équipement puis l'interface (port ou interface logique). Les suggestions proposent l'interface WAN des routeurs, les tunnels VPN, et les ports montants vers un autre équipement (un seul côté par paire d'équipements).
  - **Capacité** entrante et sortante (Mbit/s), facultative : par exemple le débit d'un abonnement Internet. Elle sert de maximum aux jauges.
  - **Sens** : « entrant » est ce que l'interface reçoit. Pour Internet, les sens s'appellent descendant et montant. *Inverser les sens* sert quand la liaison est mesurée à l'autre extrémité.
  - **Retirer une liaison** ne supprime pas l'historique de l'interface.
- **Ports** : choix d'un équipement, liste de ses interfaces avec le débit instantané (connectées seulement, au choix). Un clic ouvre les jauges et l'historique.
- **Lien direct** : `/traffic?link=<id>`, `/traffic?tab=ports&device=<id>&port=<id>`.

## Widgets du tableau de bord
- **Trafic d'un port** : jauges et historique (6 h par défaut) d'un port ou d'une interface, choisi à l'ajout.
- **Trafic d'une liaison** : jauges (capacité de la liaison) et historique d'une liaison suivie.
- **Switch : charge des ports** : bordure de chaque port à la couleur de son VLAN (comme la face avant de la fiche d'équipement, `App\Support\PortVlan`) ; face avant d'un équipement (cuivre, puis SFP ; deux rangées au-delà de 12 ports), ajustée à la largeur du widget avec des prises carrées. Chaque port actif porte deux jauges verticales, entrant et sortant, et le % d'utilisation du sens le plus chargé, rapporté à la vitesse négociée. Couleurs : orange à partir de 80 %, rouge à partir de 95 %. Valeurs du magasin partagé `/traffic/live` (toutes les 5 s) ; réglage `cfg.device_id`.
- Un clic sur un port (vue switch, *Ports les plus chargés*) ouvre une fenêtre avec ses jauges et son historique ; le titre indique ce qui est branché, nom et IP (`GET /traffic/interfaces/{interface}/attached`, `Traffic::attached` : voisin LLDP / CDP, sinon clients filaires en ligne du port, hors port montant) (`PortHistoryModal`, fourni aux widgets par `provide('openPortHistory')`), avec accès au panneau de l'équipement et à la page Trafic.
- Les trois s'ajoutent plusieurs fois. La roue dentée, en mode *Personnaliser*, change le port ou la liaison affichée. Voir [interface utilisateur](../architecture/interface-utilisateur.md#tableau-de-bord--widgets).
- **Trafic Internet** affiche maintenant le même graphique (période et zoom au choix).

## Couleurs

Les couleurs des courbes, jauges, pics, seuils d'utilisation et faces avant se règlent par utilisateur (bouton palette de l'en-tête). Elles s'appliquent aussi à la charge des liaisons sur la carte. Voir [interface utilisateur](../architecture/interface-utilisateur.md).

## Limites
- Le débit d'un équipement sans SNMP n'est connu qu'à chaque collecte.
- Volume estimé : environ 1,2 million de points bruts par jour à 10 s pour 140 interfaces connectées (environ 120 Mo pour 24 h). Les paliers agrégés pèsent peu : environ 50 000 lignes par jour pour 5 min.
