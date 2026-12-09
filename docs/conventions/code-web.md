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

## Tâches vers le moteur
- Toute action sur un équipement passe par `App\Support\Jobs::dispatch(type, device, payload)`, qui crée une ligne `net_jobs` et journalise l'action (`AuditLog`).
- Modification en deux temps : prévisualisation (`dry_run: true`) puis confirmation (`JobController::confirm`).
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
- Opérations sur équipement : `useJobFlow` (aperçu puis application) ou `runJob` (tâche directe) de `lib/useJobFlow.js`.
- Tri des colonnes : `useSort` + `SortTh`. Toutes les listes sont triables.
- Style : Tailwind v4, classes de thème (`bg-surface`, `text-muted`, `text-bad`, `text-warn`, `text-ok`, `bg-primary-soft`) ; mode sombre par la classe `dark`.
- Icônes : Lucide (`lucide-vue-next`) ; vérifier que l'icône existe avant de l'importer.
- Textes en français, dates via `lib/format.js`.

## Compilation
- `npm run build` dans `web/` avant tout déploiement (les fichiers `public/build/` sont générés).
