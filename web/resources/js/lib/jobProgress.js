import { reactive } from 'vue';

/**
 * Fenêtre de suivi des tâches du moteur (composant JobProgress, monté dans AppLayout).
 *
 * Toute tâche suivie par pollJob y apparaît si elle dure plus de SHOW_AFTER ms : étapes et détails écrits par le
 * moteur (net_job_events), vue synthétique ou détaillée. Une tâche réussie disparaît après AUTO_CLOSE ms, sauf si
 * l'utilisateur a interagi avec elle ; une tâche en échec reste affichée jusqu'à sa fermeture.
 */
const SHOW_AFTER = 1500;
const AUTO_CLOSE = 4000;
const MAX_EVENTS = 3000;

function readDetailed() {
    try {
        return localStorage.getItem('nm-job-detailed') === '1';
    } catch {
        return false;
    }
}

export const jobProgress = reactive({
    jobs: [], // tâches affichées (la plus récente en dernier)
    detailed: readDetailed(),
});

export function setDetailed(value) {
    jobProgress.detailed = value;
    try {
        localStorage.setItem('nm-job-detailed', value ? '1' : '0');
    } catch {
        /* stockage indisponible */
    }
}

const entries = new Map(); // id → entrée (une seule même si la tâche est suivie deux fois)

function show(entry) {
    if (!jobProgress.jobs.includes(entry)) jobProgress.jobs.push(entry);
}

export function dismissJob(entry) {
    clearTimeout(entry.closeTimer);
    jobProgress.jobs.splice(jobProgress.jobs.indexOf(entry) >>> 0, 1);
    if (entry.status === 'done' || entry.status === 'failed') entries.delete(entry.id);
}

export function pinJob(entry) {
    entry.pinned = true;
    clearTimeout(entry.closeTimer);
}

/** Suit une tâche : renvoie { after, update(job, events), finish(job), fail(message) }. */
export function trackJob(id, { title } = {}) {
    let entry = entries.get(id);
    if (!entry) {
        entry = reactive({
            id, title: title || null, type: null, device: null, dryRun: false, status: 'queued', error: null, progress: null,
            events: [], after: 0, pinned: false, startedAt: Date.now(), finishedAt: null, closeTimer: null,
        });
        entries.set(id, entry);
        setTimeout(() => {
            if (!entry.finishedAt) show(entry);
        }, SHOW_AFTER);
    }
    return {
        get after() {
            return entry.after;
        },
        update(job, events = []) {
            entry.type = job.type;
            entry.device = job.device_name || null;
            entry.dryRun = !!job.payload?.dry_run;
            entry.status = job.status;
            entry.progress = job.progress || null; // jauge de l'étape en cours (transfert, installation…)
            if (events.length) {
                entry.events.push(...events);
                if (entry.events.length > MAX_EVENTS) entry.events.splice(0, entry.events.length - MAX_EVENTS);
                entry.after = events[events.length - 1].id;
            }
        },
        finish(job) {
            entry.status = job.status;
            entry.error = job.error || null;
            entry.finishedAt = Date.now();
            if (!jobProgress.jobs.includes(entry)) {
                entries.delete(id);
                return;
            }
            if (job.status === 'done' && !entry.pinned) entry.closeTimer = setTimeout(() => dismissJob(entry), AUTO_CLOSE);
        },
        fail(message) {
            if (entry.finishedAt) return;
            entry.status = 'failed';
            entry.error = message;
            entry.finishedAt = Date.now();
        },
    };
}
