import axios from 'axios';

export const http = axios.create({
    headers: { 'X-Requested-With': 'XMLHttpRequest', Accept: 'application/json' },
    withXSRFToken: true,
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

/** Attend la fin d'une tâche du moteur. */
export async function pollJob(id, { interval = 1000, timeout = 180000, onUpdate } = {}) {
    const start = Date.now();
    for (;;) {
        const { data } = await http.get(`/jobs/${id}`);
        onUpdate?.(data.job);
        if (data.job.status === 'done' || data.job.status === 'failed') return data.job;
        if (Date.now() - start > timeout) {
            throw new Error("Le moteur n'a pas traité la tâche à temps (worker arrêté ?)");
        }
        await sleep(interval);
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
};
