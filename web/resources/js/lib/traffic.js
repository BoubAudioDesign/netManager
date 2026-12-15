import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { http } from './api';

/** Périodes proposées pour l'historique : [clé, durée (s), libellé]. */
export const RANGES = [
    ['1h', 3600, '1 h'],
    ['6h', 21600, '6 h'],
    ['24h', 86400, '24 h'],
    ['7d', 7 * 86400, '7 j'],
    ['30d', 30 * 86400, '30 j'],
    ['1y', 365 * 86400, '1 an'],
];

export const KIND_LABELS = { trunk: 'Trunk', internet: 'Internet', vpn: 'VPN', other: 'Autre' };

/** Libellés des deux sens : Internet = descendant / montant, sinon entrant / sortant (vu de l'interface mesurée). */
export function directionLabels(kind) {
    return kind === 'internet' ? ['Descendant', 'Montant'] : ['Entrant', 'Sortant'];
}

/** Durée lisible d'un pas de regroupement : 10 s, 2 min, 1 h, 1 j. */
export function stepLabel(s) {
    if (s < 60) return `${s} s`;
    if (s < 3600) return `${s / 60} min`;
    if (s < 86400) return `${s / 3600} h`;
    return `${s / 86400} j`;
}

/** Valeurs d'une interface dans le sens de la liaison (inversion : mesure faite côté distant). */
export function directed(iface, invert = false) {
    if (!iface) return { in: null, out: null };
    return invert ? { in: iface.tx_bps, out: iface.rx_bps } : { in: iface.rx_bps, out: iface.tx_bps };
}

// ── valeurs instantanées partagées ─────────────────────────────────────────────
// Un seul appel /traffic/live toutes les LIVE_MS pour tous les composants affichés (jauges, widgets).
const LIVE_MS = 5000;
const LIVE_BATCH = 150;
export const live = reactive({});
const subscribers = new Map();
let timer = null;
let busy = false;
let pending = null;

async function refresh() {
    if (busy || document.visibilityState !== 'visible') return;
    const ids = [...new Set([...subscribers.values()].flatMap((s) => [...s]))];
    if (!ids.length) return;
    busy = true;
    try {
        // par lots (le serveur limite le nombre d'interfaces par appel ; plusieurs faces avant le dépassent)
        for (let i = 0; i < ids.length; i += LIVE_BATCH) {
            const { data } = await http.get('/traffic/live', { params: { ids: ids.slice(i, i + LIVE_BATCH) } });
            Object.assign(live, data.interfaces);
        }
    } catch {
        // réseau ou session : nouvel essai au prochain cycle
    } finally {
        busy = false;
    }
}

function soon() {
    clearTimeout(pending);
    pending = setTimeout(refresh, 50);
}

/** Abonne le composant aux valeurs instantanées des interfaces `ids()` ; renvoie l'objet partagé `live`. */
export function useLive(ids) {
    const token = Symbol('live');
    onMounted(() => {
        watch(ids, (list) => {
            subscribers.set(token, new Set((list || []).filter(Boolean).map(Number)));
            soon();
        }, { immediate: true, deep: true });
        if (!timer) timer = setInterval(refresh, LIVE_MS);
    });
    onBeforeUnmount(() => {
        subscribers.delete(token);
        if (!subscribers.size) {
            clearInterval(timer);
            timer = null;
        }
    });
    return live;
}

// ── catalogue (liaisons, équipements) pour les widgets ─────────────────────────
const catalog = ref(null);
let catalogPromise = null;

export function useCatalog() {
    if (!catalogPromise) {
        catalogPromise = http.get('/traffic/catalog').then(({ data }) => (catalog.value = data)).catch(() => (catalogPromise = null));
    }
    return catalog;
}

export function reloadCatalog() {
    catalogPromise = null;
    return useCatalog();
}

/** Interfaces d'un équipement (choix d'un port). */
export async function deviceInterfaces(deviceId) {
    const { data } = await http.get(`/traffic/devices/${deviceId}/interfaces`);
    return data;
}
