import { AlertTriangle, Activity, Cable, Gauge, History, HardDrive, Inbox, Laptop, ListOrdered, Network, Server, Wifi, Zap } from 'lucide-vue-next';
import StatTile from '../Components/ui/StatTile.vue';
import WanTraffic from './widgets/WanTraffic.vue';
import AccessPoints from './widgets/AccessPoints.vue';
import BusiestPorts from './widgets/BusiestPorts.vue';
import RecentJobs from './widgets/RecentJobs.vue';
import PortTraffic from './widgets/PortTraffic.vue';
import PortConfig from './widgets/PortConfig.vue';
import LinkTraffic from './widgets/LinkTraffic.vue';
import LinkConfig from './widgets/LinkConfig.vue';
import SwitchLoad from './widgets/SwitchLoad.vue';
import SwitchConfig from './widgets/SwitchConfig.vue';

/**
 * Widgets du tableau de bord.
 *
 * Chaque entrée : titre et description (catalogue « Ajouter un widget »), icône, composant, largeurs proposées
 * (colonnes sur 12) et props(data) qui extrait de la prop `data` de la page ce dont le composant a besoin.
 * L'identifiant et les données côté serveur sont déclarés dans app/Support/Dashboard.php (WIDGETS).
 *
 * Widget « multiple » (multi: true) : ajoutable plusieurs fois, chaque exemplaire avec ses réglages (`cfg`), saisis
 * dans le composant `config` (v-model sur cfg) à l'ajout puis depuis la roue dentée ; `ready(cfg)` dit si le réglage
 * est complet. Le composant du widget reçoit `cfg` et charge lui-même ses données.
 */
const TILE_WIDTHS = [2, 3, 4, 6];
const PANEL_WIDTHS = [4, 6, 8, 12];

const tile = (id, icon, title, description, props) => ({
    id, title, description, icon, component: StatTile, widths: TILE_WIDTHS,
    props: ({ stats }) => (stats ? { icon, label: title, ...props(stats) } : null),
});

export const WIDGETS = [
    tile('devices', Server, 'Équipements en ligne', 'Équipements gérés joignables, et le nombre hors ligne (hors pannes acquittées).', (s) => ({
        value: `${s.devices_online} / ${s.devices_total}`,
        tone: s.devices_offline ? 'bad' : 'ok', href: '/devices',
        hint: [s.devices_offline ? `${s.devices_offline} hors ligne` : s.devices_acked ? 'Aucun défaut' : 'Tous joignables',
            s.devices_acked ? `${s.devices_acked} acquitté${s.devices_acked > 1 ? 's' : ''}` : null].filter(Boolean).join(' · '),
    })),
    tile('clients_wifi', Wifi, 'Clients wifi', 'Clients Wi-Fi actuellement en ligne.', (s) => ({
        value: s.clients_wifi ?? 0, href: '/clients',
    })),
    tile('clients_wired', Laptop, 'Clients filaires', 'Clients filaires actuellement en ligne.', (s) => ({
        value: s.clients_wired ?? 0, href: '/clients',
    })),
    tile('poe', Zap, 'Consommation PoE', 'Puissance fournie aux appareils alimentés par les switches.', (s) => ({
        value: `${s.poe_watts ?? 0} W`, tone: 'warn',
    })),
    tile('pending', Inbox, "En attente d'adoption", "Équipements découverts qui attendent d'être adoptés.", (s) => ({
        value: s.pending ?? 0, tone: s.pending ? 'primary' : 'ok', href: '/devices',
    })),
    tile('failures', AlertTriangle, 'Échecs (24 h)', 'Tâches en échec ces dernières 24 heures.', (s) => ({
        value: s.jobs_failed ?? 0, tone: s.jobs_failed ? 'bad' : 'ok', href: '/journal?status=failed',
    })),
    {
        id: 'wan_traffic', title: 'Trafic Internet', description: "Débit de l'interface WAN du routeur principal sur 24 heures.",
        icon: Activity, component: WanTraffic, widths: PANEL_WIDTHS, props: ({ wan }) => (wan === undefined ? null : { wan }),
    },
    {
        id: 'aps', title: 'Bornes wifi', description: 'État des bornes et nombre de clients connectés.',
        icon: Network, component: AccessPoints, widths: PANEL_WIDTHS, props: ({ aps }) => (aps ? { aps } : null),
    },
    {
        id: 'busiest_ports', title: 'Ports les plus chargés', description: 'Les six ports physiques au plus fort débit.',
        icon: ListOrdered, component: BusiestPorts, widths: PANEL_WIDTHS, props: ({ busiest }) => (busiest ? { busiest } : null),
    },
    {
        id: 'recent_jobs', title: 'Activité récente', description: 'Les dernières tâches lancées et leur résultat.',
        icon: History, component: RecentJobs, widths: PANEL_WIDTHS, props: ({ jobs }) => (jobs ? { jobs } : null),
    },
    {
        id: 'port', title: "Trafic d'un port", description: "Jauges temps réel et historique d'un port ou d'une interface (VLAN, tunnel…).",
        icon: Cable, component: PortTraffic, widths: [3, ...PANEL_WIDTHS], props: () => ({}),
        multi: true, config: PortConfig, ready: (cfg) => !!cfg?.interface_id,
    },
    {
        id: 'link', title: "Trafic d'une liaison", description: 'Jauges et historique d\'une liaison suivie : Internet, VPN, trunk…',
        icon: Gauge, component: LinkTraffic, widths: [3, ...PANEL_WIDTHS], props: () => ({}),
        multi: true, config: LinkConfig, ready: (cfg) => !!cfg?.link_id,
    },
    {
        id: 'switch', title: 'Switch : charge des ports', description: "Face avant d'un équipement, avec dans chaque prise active ses jauges entrant / sortant et son % d'utilisation.",
        icon: HardDrive, component: SwitchLoad, widths: [6, 8, 12], props: () => ({}),
        multi: true, config: SwitchConfig, ready: (cfg) => !!cfg?.device_id,
    },
];

export const WIDGET_MAP = Object.fromEntries(WIDGETS.map((w) => [w.id, w]));

/** Libellé d'une largeur (colonnes sur 12). */
export const WIDTH_LABELS = { 2: '1/6', 3: '1/4', 4: '1/3', 6: '1/2', 8: '2/3', 12: 'Pleine largeur' };

/** Classes de grille par largeur : écran large = largeur choisie, écrans plus étroits = largeur élargie. */
export const SPAN_CLASSES = {
    2: 'col-span-6 md:col-span-4 xl:col-span-2',
    3: 'col-span-6 md:col-span-4 xl:col-span-3',
    4: 'col-span-12 md:col-span-6 xl:col-span-4',
    6: 'col-span-12 xl:col-span-6',
    8: 'col-span-12 xl:col-span-8',
    12: 'col-span-12',
};
