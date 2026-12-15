# Interface utilisateur (principes)

Principes de conception repris à l'identique de l'ancien PLAN.md (version 0.2.1207). Pratique de développement : [conventions web](../conventions/code-web.md).


Interface **simple et épurée, dans l'esprit de UniFi Network** :

- **Thème clair / sombre** : bascule manuelle + suivi automatique de la préférence système,
  choix mémorisé par utilisateur.
- **Couleurs des graphiques et jauges** (bouton palette de l'en-tête, `Components/ChartColors.vue`) : jetons CSS `--nm-traffic-in`, `--nm-traffic-out`, `--nm-traffic-in-peak`, `--nm-traffic-out-peak`, `--nm-load-ok`, `--nm-load-warn`, `--nm-load-crit` et `--nm-port-*`. Valeurs par défaut propres à chaque thème dans `app.css` ; les choix de l'utilisateur les remplacent pour les deux thèmes (style en ligne sur `<html>`, `lib/colors.js`). Ils sont enregistrés dans `users.chart_colors` (`PUT /me/chart-colors`, clés limitées à `AuthController::COLOR_KEYS`, valeurs `#rrggbb`). Les composants SVG / Tailwind lisent `var(--nm-…)` (classes `bg-traffic-in`, `bg-load-warn`…). ECharts et Cytoscape lisent la valeur par `token()` et se redessinent quand `colorsVersion` change. Toute nouvelle couleur de graphique passe par un de ces jetons, pas par une valeur en dur.
- **Navigation** : barre latérale compacte à icônes — Tableau de bord, Topologie, Trafic, Équipements,
  Clients, Wifi, VLAN / Réseaux, Routeur (IP, DHCP, DNS, Firewall, QoS), Journal, Paramètres.
- **Tableau de bord** : widgets (tuiles d'état, trafic WAN, bornes, ports les plus chargés, activité récente)
  que chaque utilisateur réorganise, redimensionne, ajoute ou retire ; disposition enregistrée dans son profil.
  Voir [Tableau de bord : widgets](#tableau-de-bord--widgets).
- **Topologie** : carte interactive routeur → switches → bornes → clients, état coloré des liens.
- **Listes** (équipements, clients) : tableaux sobres avec pastilles d'état, recherche et filtres.
- **Panneau latéral de détail** : un clic sur un équipement, un port ou un client ouvre un tiroir
  à droite (vue d'ensemble, ports, configuration, statistiques) sans quitter la page.
- **Vue « face avant » des switches** : ports colorés selon l'état (éteint / 100M / 1G / 10G),
  icône PoE, VLAN au survol ; clic ⇒ configuration du port.
- **Modifications** : formulaires courts, prévisualisation du diff avant application,
  notifications de progression des jobs (toasts).
- Responsive (consultation sur tablette / mobile), en français.
- permettre un tri sur les colonnes des tableaux.

---

## Tableau de bord : widgets

- **Grille de 12 colonnes** ; chaque widget a une largeur parmi 2, 3, 4, 6, 8 ou 12 colonnes (1/6 à pleine largeur). Sur les écrans plus étroits, la largeur est élargie automatiquement. La hauteur suit le contenu ; les widgets d'une même rangée s'alignent sur le plus haut.
- **Disposition** : `users.dashboard_layout`, liste `[{id, type, w, cfg}]` dans l'ordre d'affichage ; `null` = disposition par défaut. `type` vaut `id` pour un widget unique ; un widget **multiple** (`Dashboard::MULTI` : `port`, `link`, `switch`) a un identifiant par exemplaire (`port-ab12cd34`) et ses réglages `cfg` (entiers autorisés : `interface_id`, `link_id`, `device_id`). Enregistrée par `PUT /me/dashboard-layout` (`{layout: [...]}` ou `{layout: null}`), à chaque déplacement, changement de largeur, ajout ou retrait.
- **Données** : le serveur ne calcule que celles des widgets affichés (prop `data` : `stats`, `wan`, `busiest`, `aps`, `jobs`), rechargées toutes les 5 s, sauf pendant la personnalisation.
- **Tableaux enregistrés** : table `dashboards` (modèle `SavedDashboard` : propriétaire, nom, disposition, `shared`, `public_token`).
  - Affichage par `/?board=id` : le sien, ou un tableau partagé (`visibleTo`).
  - Seul le propriétaire le modifie : `PUT` / `DELETE /dashboards/{board}` ; la disposition éditée est enregistrée sur le tableau affiché.
  - Création par `POST /dashboards` ; `shared` n'est possible que pour un administrateur.
- **Lien public** (`POST` / `DELETE /dashboards/{board}/public`, administrateurs, sur leurs tableaux) : `/d/{jeton}` affiche la page `Public/Dashboard`, sans menu et sans authentification.
  - Les widgets appellent toujours `/traffic/…` ; `setPublicToken` (`lib/api.js`) réécrit ces appels vers `/d/{jeton}/traffic/…`.
  - `PublicDashboardController` ne sert que les ports, équipements et liaisons du tableau (`Dashboard::scope`).
  - Voir la [décision 0011](../decisions/0011-tableau-de-bord-public-par-lien.md).
- **Ajouter un widget** :
  1. `web/app/Support/Dashboard.php` : entrée dans `WIDGETS` (`id => [données utilisées, largeur par défaut]`) et, pour une nouvelle donnée, sa source dans `data()` ;
  2. composant Vue dans `web/resources/js/Dashboard/widgets/` (une `Card` de classe `h-full`, ou une `StatTile` pour une tuile) ; pour ouvrir le panneau d'un équipement, `inject('openDevice')` ;
  3. entrée dans `web/resources/js/Dashboard/registry.js` : titre, description et icône (catalogue « Ajouter un widget »), composant, largeurs proposées, `props(data)` qui renvoie `null` tant que les données ne sont pas chargées.
  Widget multiple : `multi: true`, composant de réglage `config` (v-model sur `cfg`, affiché à l'ajout et par la roue dentée), `ready(cfg)` ; le widget reçoit `cfg` et charge ses données lui-même (ex. `useLive`, `TrafficHistory`).
  Un nouveau widget n'apparaît pas chez les utilisateurs qui ont déjà personnalisé leur tableau de bord : ils l'ajoutent depuis le catalogue.
