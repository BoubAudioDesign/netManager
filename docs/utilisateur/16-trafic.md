# 16. Trafic

La page **Trafic** montre le débit des liaisons importantes (Internet, VPN, liens entre switches) et de n'importe quel port, en temps réel et dans le temps.

## Les liaisons

Une liaison est une interface que vous avez choisi de suivre : l'accès Internet du routeur, un tunnel VPN, le lien entre deux switches…

Chaque carte affiche deux **jauges** : le débit entrant et le débit sortant (pour Internet : **descendant** et **montant**). La jauge se remplit par rapport à la capacité de la liaison, ou à défaut la vitesse du port. Elle passe en orange au-delà de 80 % et en rouge au-delà de 95 %. Les valeurs se mettent à jour toutes les 5 secondes.

Une petite horloge signale un équipement sans sondage SNMP. Son débit n'est relevé qu'à chaque collecte, environ toutes les 2 minutes.

Cliquez sur une carte pour afficher son **historique**.

> **Capture à faire** : la page Trafic avec plusieurs liaisons et l'historique d'une liaison ouvert (`images/trafic-liaisons.png`).

### Ajouter une liaison (opérateurs)

1. Cliquez sur **Ajouter une liaison**.
2. Cliquez sur une **suggestion**, par exemple l'accès Internet du routeur, un tunnel WireGuard ou un lien entre switches. Vous pouvez aussi choisir l'équipement, puis l'interface : un port ou une interface logique (VLAN, tunnel).
3. Donnez-lui un **nom** et un **type** : Trunk, Internet, VPN ou Autre.
4. Facultatif : indiquez la **capacité** dans chaque sens, en Mbit/s, par exemple 1000 / 500 pour un abonnement Internet. Elle sert de maximum aux jauges.
5. **Inverser les sens** : à cocher si l'interface choisie se trouve à l'autre bout de la liaison. Par défaut, « entrant » est ce que l'interface reçoit.
6. Cliquez sur **Enregistrer**.

Le crayon modifie une liaison ; la corbeille arrête son suivi. L'historique de l'interface est conservé.

## Les ports

L'onglet **Ports** liste les interfaces d'un équipement avec leur débit instantané. **Connectées seulement** masque les ports débranchés. Cliquez sur une ligne pour voir ses jauges et son historique.

Le panneau d'un port (chapitre 4) affiche aussi ses jauges, avec un bouton **Historique**.

## L'historique

- Choisissez la **période** au-dessus du graphique : 1 h, 6 h, 24 h, 7 j, 30 j ou 1 an. Chaque graphique s'ouvre sur 1 h.
- **Zoomer** :
  - avec la molette, ou avec le curseur sous le graphique (dans un widget du tableau de bord : Ctrl + molette) ;
  - faites glisser le graphique pour vous déplacer dans le temps ;
  - la partie zoomée est rechargée avec plus de détail ;
  - le bouton qui affiche les dates zoomées revient à la période choisie.
- Les courbes montrent le **débit moyen**. Pour voir les **pics**, cliquez sur « Pic entrant » ou « Pic sortant » dans la légende.
- Une interruption de la courbe signifie que le port était déconnecté ou l'équipement injoignable.

Précision conservée :

| Ancienneté | Précision |
|---|---|
| Dernières 24 heures | chaque sondage (10 s par défaut) |
| Jusqu'à 8 jours | 5 minutes |
| Jusqu'à 90 jours | 1 heure |
| Jusqu'à 2 ans | 1 jour |

La durée des 24 heures et l'intervalle de sondage se règlent dans **Paramètres → Temps réel** (chapitre 13).

Les couleurs des courbes et des jauges se changent avec le bouton palette de l'en-tête (chapitre 1, *Couleurs des graphiques et jauges*).

## Sur le tableau de bord

Deux widgets reprennent ces informations (chapitre 2) : **Trafic d'un port** et **Trafic d'une liaison**. Vous pouvez en ajouter autant que vous voulez, chacun avec son port ou sa liaison.

Voir aussi : [Tableau de bord](02-tableau-de-bord.md), [Ports et PoE](04-ports-et-poe.md), [Paramètres](13-parametres.md).
