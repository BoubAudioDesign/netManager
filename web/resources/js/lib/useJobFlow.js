import { ref } from 'vue';
import { router } from '@inertiajs/vue3';
import { errorMessage, http, pollJob } from './api';
import { toastError, toastSuccess } from './toasts';

/**
 * Cycle « prévisualiser → appliquer » d'une modification exécutée par le moteur.
 * state : idle | previewing | preview | applying | done | error
 */
export function useJobFlow({ successMessage = 'Modification appliquée.', reloadOnly = null, onApplied } = {}) {
    const state = ref('idle');
    const changes = ref([]);
    const error = ref(null);
    const needsForce = ref(false);
    const previewJob = ref(null);

    function reset() {
        state.value = 'idle';
        changes.value = [];
        error.value = null;
        previewJob.value = null;
    }

    async function preview(request) {
        state.value = 'previewing';
        error.value = null;
        needsForce.value = false;
        try {
            const { data } = await request();
            const job = await pollJob(data.job.id);
            if (job.status === 'failed') {
                // garde-fou du moteur (port montant détecté par l'équipement) : confirmation renforcée proposée
                if (job.result?.guardrail) needsForce.value = true;
                throw new Error(job.error || 'Prévisualisation en échec');
            }
            previewJob.value = job;
            changes.value = job.result?.changes || [];
            state.value = 'preview';
        } catch (e) {
            const errs = e?.response?.data?.errors;
            if (errs?.force) needsForce.value = true;  // garde-fou côté site (port montant connu de netManager)
            error.value = errorMessage(e);
            state.value = 'error';
        }
    }

    async function apply() {
        if (!previewJob.value) return;
        state.value = 'applying';
        try {
            const { data } = await http.post(`/jobs/${previewJob.value.id}/confirm`);
            const job = await pollJob(data.job.id, { timeout: 300000 });
            if (job.status === 'failed') throw new Error(job.error || 'Application en échec');
            state.value = 'done';
            toastSuccess(successMessage);
            router.reload(reloadOnly ? { only: reloadOnly } : {});
            onApplied?.(job);
        } catch (e) {
            error.value = errorMessage(e);
            state.value = 'error';
            toastError(error.value);
        }
    }

    return { state, changes, error, needsForce, preview, apply, reset };
}

/** Lance une tâche directe (sans prévisualisation) et notifie le résultat. */
export async function runJob(request, { pending, success, reload = true } = {}) {
    try {
        const { data } = await request();
        const job = await pollJob(data.job.id, { timeout: 300000 });
        if (job.status === 'failed') throw new Error(job.error || 'Tâche en échec');
        if (success) toastSuccess(typeof success === 'function' ? success(job) : success);
        if (reload) router.reload();
        return job;
    } catch (e) {
        toastError(errorMessage(e));
        if (reload) router.reload();
        return null;
    } finally {
        pending?.();
    }
}
