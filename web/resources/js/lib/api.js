import axios from 'axios';
import { trackJob } from './jobProgress';

export const http = axios.create({
    headers: { 'X-Requested-With': 'XMLHttpRequest', Accept: 'application/json' },
    withXSRFToken: true,
});

/**
 * Tableau de bord publié (/d/{token}, sans authentification) : les appels de données des widgets (/traffic/…)
 * passent par les routes du lien, limitées à ce que le tableau affiche.
 */
let publicToken = null;
export function setPublicToken(token) {
    publicToken = token;
}
http.interceptors.request.use((config) => {
    if (publicToken && typeof config.url === 'string' && config.url.startsWith('/traffic/')) {
        config.url = `/d/${publicToken}${config.url}`;
    }
    return config;
});

export function errorMessage(error) {
    const data = error?.response?.data;
    if (data?.errors) {
        const first = Object.values(data.errors)[0];
        if (first?.length) return first[0];
    }
    return data?.message || error?.message || 'Erreur inconnue';
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Attend la fin d'une tâche du moteur. Par défaut, une tâche qui dure ouvre la fenêtre de suivi (lib/jobProgress) :
 * toute action longue montre ainsi son avancement. progress: false pour un suivi silencieux.
 */
export async function pollJob(id, { interval = 1000, timeout = 180000, onUpdate, progress = true, title } = {}) {
    const start = Date.now();
    const track = progress ? trackJob(id, { title }) : null;
    try {
        for (;;) {
            const { data } = await http.get(`/jobs/${id}`, track ? { params: { after: track.after } } : undefined);
            track?.update(data.job, data.events);
            onUpdate?.(data.job);
            if (data.job.status === 'done' || data.job.status === 'failed') {
                track?.finish(data.job);
                return data.job;
            }
            if (Date.now() - start > timeout) {
                throw new Error("Le moteur n'a pas traité la tâche à temps (worker arrêté ?)");
            }
            await sleep(interval);
        }
    } catch (e) {
        track?.fail(errorMessage(e));
        throw e;
    }
}

export const JOB_LABELS = {
    collect: 'Synchronisation',
    discover: 'Découverte',
    apply: 'Configuration',
    wifi_apply: 'Wifi',
    adopt: 'Adoption',
    test: 'Test de connexion',
    presence: 'Joignabilité',
    export: 'Export de configuration',
    port_bounce: 'Redémarrage de port',
    firewall_read: 'Lecture du pare-feu',
    firewall_apply: 'Pare-feu',
    macvlan_sync: 'Synchronisation MAC / VLAN',
    client_scan: "Analyse d'un client",
    firmware_upgrade: 'Mise à jour du firmware',
    firmware_reboot: 'Redémarrage (firmware)',
    firmware_check: 'Recherche de mise à jour',
};
