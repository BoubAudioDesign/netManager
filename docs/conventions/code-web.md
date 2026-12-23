# Conventions web (Laravel et Vue)

Chemin : `web/`.

## Contrôleurs et routes
- Un contrôleur par domaine dans `app/Http/Controllers/` (ex. `FirewallController`, `VlanController`).
- Routes dans `routes/web.php`, regroupées par rôle :
  - lecture : `auth` ;
  - écriture : `role:operator` + `scope` (restriction par groupe d'équipements) ;
  - administration : `role:admin`.
- Ressources : `POST` création, `PUT` modification, `DELETE` suppression.
- Actions : `POST /<domaine>/{id}/<action>` (ex. `/firewall/{device}/apply`, `/firewall/{device}/block-client`).
- Une suppression d'un élément géré par le routeur ne le retire pas du routeur : elle prépare un changement, appliqué ensuite depuis la page concernée.

## Contenu des pages
- Les pages web montrent l'état du réseau et les actions possibles, jamais l'avancement du projet (fonctions faites ou à venir, phases, feuille de route). Ces informations restent dans [docs/suivi/](../suivi/avancement.md).

## Messages dans les pages
- Limiter les bandeaux et paragraphes d'avertissement. Un état visuel sur l'élément concerné est préféré : bouton mis en avant, badge, icône ou couleur, avec l'explication au survol (`title`). Exemple : configuration non enregistrée → bouton « Enregistrer la config » en couleur, sans bandeau.
- Un bandeau reste justifié pour une erreur bloquante ou une action requise que rien d'autre ne signale.

## Tâches vers le moteur
- Toute action sur un équipement passe par `App\Support\Jobs::dispatch(type, device, payload)`, qui crée une ligne `net_jobs` et journalise l'action (`AuditLog`).
- Modification en deux temps : prévisualisation (`dry_run: true`) puis confirmation (`JobController::confirm`). Toujours passer par `useJobFlow` :
  - la requête reçoit `dryRun` et l'envoie dans `dry_run` (`flow.preview((dry) => http.put(url, { ...form, dry_run: dry }))`) ;
  - le libellé du bouton vient de `flow.label` (« Prévisualiser » ou « Appliquer »).

  Formulaires de port : `useJobFlow({ forceable: true })` (`forceWarning` : conséquence rappelée dans la confirmation, par défaut celle d'un port montant ; ex. page Routeur). La requête reçoit aussi `forced` (`force: form.force || forced`) ; sur un garde-fou, la confirmation est demandée aussitôt, puis la requête est relancée avec force.

  Avec le réglage global « Appliquer sans prévisualisation » (`app.skipPreview`, `useSkipPreview`), la requête part avec `dry_run: false`. Un écran qui ne sait faire qu'une prévisualisation est confirmé aussitôt.
- Les prévisualisations ne sont jamais journalisées comme modifications.

## Droits
- Rôles : `operator` (modifier), `admin` (administrer). La lecture seule est le cas par défaut.
- Un verrou sur une règle pare-feu ne peut être posé ou retiré que par un administrateur.
- `EnsureDeviceScope` restreint un groupe à ses équipements ; toute nouvelle route qui agit sur un équipement doit y passer, ou être ajoutée explicitement à `NEUTRAL` si elle n'agit sur aucun équipement.

## Données présentées
- Les rendus passent par `App\Support\Presenter` (équipements, clients, interfaces) pour garder un format unique entre pages et panneaux.
- Les pages reçoivent leurs données par `Inertia::render('Domaine/Page', [...])`.

## Pages Vue
- Pages : `resources/js/Pages/<Domaine>/Index.vue` (`Devices/Show.vue` pour un équipement).
- Composants partagés : `resources/js/Components/` ; primitives d'interface dans `Components/ui/`.
- Données qui se rafraîchissent : `useAutoRefresh([...props], { ms, paused })` (`lib/useAutoRefresh.js`). Le rafraîchissement est suspendu pendant une édition.
- Messages de confirmation : `redirect()->with('success' | 'error', …)` côté contrôleur ; la mise en page les affiche une seule fois
  (`flash.id` partagé par `HandleInertiaRequests`, `toastFlash` de `lib/toasts.js`), même quand la page se rafraîchit ensuite.
- Opérations sur équipement : `useJobFlow` (aperçu puis application) ou `runJob` (tâche directe) de `lib/useJobFlow.js`.
- Presse-papiers : toujours `copyText` (`lib/clipboard.js`), jamais `navigator.clipboard` directement. netManager est servi en HTTP, où cette API n'existe pas ; `copyText` se replie sur `execCommand('copy')`.
- Fenêtres : `ui/Modal` (boîte de dialogue) et `ui/Drawer` (fiche latérale) se ferment avec Échap. Toute autre fenêtre ou menu superposé s'inscrit avec `useEscape(() => ouvert, fermer)` (`lib/escape.js`) : un appui ferme seulement la fenêtre ouverte en dernier.
- **Bulle d'aide** (`Components/HelpBubble.vue`, BugTrack) : au niveau `z-25`. Une fenêtre, une fiche ou une notification doit rester au-dessus (`z-30` ou plus).
- **Nom d'un équipement** : toujours `devices.name`, le nom donné dans netManager, jamais celui que l'équipement annonce (LLDP / CDP `remote_identity`, nom d'hôte). Voisin d'un port : `interfaces.neighbor_name` (nom netManager du voisin connu) ou `neighbors.remoteDevice->name`, et `remote_identity` seulement pour un voisin inconnu.
- **Actions longues** : toute tâche du moteur est attendue avec `pollJob` (directement ou via `useJobFlow` / `runJob`), qui ouvre
  d'office la fenêtre de suivi (`Components/JobProgress.vue`, `lib/jobProgress.js`) si elle dure plus de 1,5 s. Ne pas écrire de boucle
  d'attente maison. `progress: false` uniquement pour un suivi en arrière-plan qui a déjà son propre affichage détaillé.
  Côté moteur, la tâche annonce ses étapes (voir [code-python](code-python.md#avancement-des-tâches)).
- Fonction propre à une capacité de plug-in (ex. journal en direct, capacité `log`) : bouton affiché seulement si `device.capabilities`
  la contient (`App\Support\Plugins`).
- Listes : voir [Listes et tableaux](#listes-et-tableaux).
- Style : Tailwind v4, classes de thème (`bg-surface`, `text-muted`, `text-bad`, `text-warn`, `text-ok`, `bg-primary-soft`) ; mode sombre par la classe `dark`.
- Icônes : Lucide (`lucide-vue-next`) ; vérifier que l'icône existe avant de l'importer.
- Textes en français, dates via `lib/format.js`.

## Noms de ports
- Port physique d'un nom d'interface : toujours `App\Support\PortName::physical` (port d'un bridge MikroTik « bridge-MAIN/ether6 » → « ether6 » ; un nom numéroté « GigabitEthernet1/0/48 » ou « 1/1 » reste entier). Ne jamais couper au dernier « / ».
- Affichage d'un port : son **numéro** seulement (`PortName::number` côté serveur, champs `number` des interfaces et `port_number` des clients ; `portNum`, `portNumber`, `clientPort` dans `lib/format.js`). Le nom complet et la description vont dans l'infobulle (`portTitle`, `clientPortTitle`). Exceptions : les liaisons de la carte et les interfaces logiques (VLAN, bridge) gardent leur nom.
- Nom choisi d'un port (champ « Nom du port ») : `PortName::label` (MikroTik : partie du nom d'interface après le nom d'usine ; ailleurs : description).

## Listes et tableaux
Règles à appliquer à toute nouvelle liste, et aux listes existantes quand on les modifie. Modèles : pages Clients et Authentification réseau.
- **Tri** : toutes les colonnes utiles sont triables (`useSort` + `SortTh`, `lib/useSort.js`). Le tri est mémorisé dans le navigateur par liste (identifiant unique, ex. `clients`, `access-endpoints`) ; vides toujours en dernier, ordre naturel (adresses IP, noms de ports).
- **Ordre manuel** : une liste d'objets (pas un journal) active le glisser-déplacer avec `useSort(items, id, columns, { reorder: true })`, `v-bind="sort.dragRow(row)"` sur la ligne et `<OrderReset :sort="sort" />` dans la balise `<table>`. Sans tri actif, l'ordre manuel de l'utilisateur remplace l'ordre d'origine. Une liste regroupée en sections suit l'ordre manuel quand il existe (`sort.manual`), au lieu du tri par nom.
- **Barre d'outils** sous les onglets : recherche (icône loupe, texte d'aide listant les champs cherchés), filtres (listes déroulantes, interrupteurs comme « En ligne uniquement »), puis à droite le bouton d'ajout.
- **Onglets** (`Tabs`) avec le nombre d'éléments, quand la liste se découpe naturellement (ex. Tous / Wifi / Filaires).
- **Regroupement** : quand les éléments appartiennent à des groupes, un filtre « Tous les groupes / <groupe> / Sans groupe » ; sans filtre, la liste est découpée en sections (un `<tbody>` par section) : groupes par ordre alphabétique, puis les sections « Sans groupe » / « Non déclarés » en dernier, sections vides masquées. Dans chaque section, tri par nom par défaut, ou selon la colonne de tri choisie.
- **En-tête de section** : composant `Components/ui/SectionRow.vue` (pastille de couleur du groupe, nom, nombre d'éléments). Chaque section est **repliable** : clic sur l'en-tête pour replier / déplier, Alt + clic pour toutes les sections. État géré par `useCollapse(id, { expandWhen })` (`lib/useCollapse.js`), mémorisé dans le navigateur par liste ; `expandWhen` (ex. recherche en cours) déplie tout pour ne masquer aucun résultat.
- **Ligne** : clic sur la ligne pour ouvrir le détail ou l'édition ; actions secondaires dans la dernière colonne, avec `@click.stop`. Élément hors ligne ou inactif atténué (`opacity-55`).
- **Liste vide** : `EmptyState` avec une phrase qui explique d'où viennent les données.

## Compilation
- `npm run build` dans `web/` avant tout déploiement (les fichiers `public/build/` sont générés).
